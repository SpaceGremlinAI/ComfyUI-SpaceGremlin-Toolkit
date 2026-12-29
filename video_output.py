"""Video Output: one save node for two needs.

- Playback: MP4 (H.264, H.265 or AV1) + AAC, with CRF, VBR or CBR, on the NVIDIA encoder or the CPU.
- Editing: MOV ProRes + PCM, readable by DaVinci Resolve on Linux.

Save writes the file on every run, Preview only makes a quick H.264 copy. Either way the original frames of
the last run are kept in ComfyUI's temp folder (on disk, not in RAM), and the "Save this video" button encodes them again as often as needed, with the
settings shown on the node at that moment.

Encoding goes through PyAV, which ships with ComfyUI: no external ffmpeg needed.
"""

import asyncio
import json
import logging
import os
import re
import shutil
import sys
import time
import uuid
from collections import OrderedDict
from fractions import Fraction

import av
import numpy as np
from aiohttp import web

import comfy.model_management
import comfy.utils
import folder_paths
from comfy.cli_args import args
from server import PromptServer

AUDIO_RATE = 48000

# format -> (CPU encoder, NVIDIA encoder, codec tag, plays in a browser)
PLAYBACK = {
    "MP4 H.264": ("libx264", "h264_nvenc", None, True),
    "MP4 H.265": ("libx265", "hevc_nvenc", "hvc1", False),
    "MP4 AV1": ("libsvtav1", "av1_nvenc", None, True),
}
# profile -> (prores_ks profile, pixel format)
EDITING = {
    "ProRes 422 LT": ("lt", "yuv422p10le"),
    "ProRes 422": ("standard", "yuv422p10le"),
    "ProRes 422 HQ": ("hq", "yuv422p10le"),
    "ProRes 4444": ("4444", "yuv444p10le"),
}
SETTINGS = ("folder", "filename", "mode", "prores_profile", "format", "encoder", "rate_control",
            "crf", "bitrate_mbps", "max_bitrate_mbps", "embed_workflow")


# ---------------------------------------------------------------- file names

def resolve_folder(folder):
    """Empty = ComfyUI output, relative = inside output, absolute = anywhere."""
    folder = os.path.expanduser((folder or "").strip().strip('"'))
    return os.path.abspath(os.path.join(folder_paths.get_output_directory(), folder))


def expand_date(text):
    now = time.localtime()
    values = {
        "yyyy": f"{now.tm_year:04}", "yy": f"{now.tm_year % 100:02}",
        "MM": f"{now.tm_mon:02}", "M": str(now.tm_mon), "dd": f"{now.tm_mday:02}", "d": str(now.tm_mday),
        "hh": f"{now.tm_hour:02}", "h": str(now.tm_hour), "mm": f"{now.tm_min:02}", "m": str(now.tm_min),
        "ss": f"{now.tm_sec:02}", "s": str(now.tm_sec),
    }

    def one(match):
        return re.sub("|".join(values), lambda m: values[m.group(0)], match.group(1))

    return re.sub(r"%date:([^%]+)%", one, text)


def clean_name(name):
    """Keeps "/" for subfolders, drops what file systems refuse."""
    parts = []
    for part in name.replace("\\", "/").split("/"):
        part = re.sub(r'[<>:"|?*\x00-\x1f]', "_", part).strip(" .")
        if part:
            parts.append(part)
    return parts or ["Video_%counter%"]


def claim_file(folder, name, extension, tokens):
    """Creates the next free file and returns its path. Never overwrites anything."""
    name = expand_date(name)
    for token, value in tokens.items():
        name = name.replace(f"%{token}%", str(value))
    *subfolders, base = clean_name(name)
    folder = os.path.join(folder, *(part.replace("%counter%", "") or "_" for part in subfolders))
    os.makedirs(folder, exist_ok=True)

    before, found, after = base.partition("%counter%")
    after = after.replace("%counter%", "")
    counter = 1
    if found:
        # Any extension counts, so the .mov and the .mp4 of a shoot never share a number by accident.
        pattern = re.compile(re.escape(before) + r"(\d+)" + re.escape(after) + r"\.\w+$")
        used = [int(m.group(1)) for m in map(pattern.match, os.listdir(folder)) if m]
        counter = max(used, default=0) + 1
    while True:
        path = os.path.join(folder, (f"{before}{counter:03}{after}" if found else before) + extension)
        try:
            os.close(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644))
            return path
        except FileExistsError:
            if found:
                counter += 1
            else:
                before, found = before + "_", True


# ------------------------------------------------------------------ encoding

def rate_options(encoder, rate_control, crf, bitrate, max_bitrate):
    """Encoder settings for CRF (constant quality), VBR (average + peak) or CBR (fixed)."""
    nvidia = encoder.endswith("_nvenc")
    options = {"preset": "p5", "tune": "hq"} if nvidia else {"preset": "8" if encoder == "libsvtav1" else "medium"}
    average, peak = int(bitrate * 1_000_000), int(max(bitrate, max_bitrate) * 1_000_000)

    if rate_control == "CRF":
        # NVENC has no CRF: CQ is its constant quality mode, and 0 would mean "automatic".
        options.update({"rc": "vbr", "cq": str(max(1, crf)), "b": "0"} if nvidia else {"crf": str(crf)})
    elif rate_control == "VBR":
        options["b"] = str(average)
        if nvidia:
            options["rc"] = "vbr"
        if encoder != "libsvtav1":  # SVT-AV1 refuses a peak in VBR
            options.update(maxrate=str(peak), bufsize=str(peak * 2))
    else:
        options.update(b=str(average), maxrate=str(average), bufsize=str(average))
        if nvidia:
            options["rc"] = "cbr"
        elif encoder == "libx264":
            options.update({"minrate": str(average), "x264-params": "nal-hrd=cbr"})
        elif encoder == "libsvtav1":
            options["svtav1-params"] = "pred-struct=1"  # the only structure SVT-AV1 allows in CBR
    if encoder == "libx265":
        options["x265-params"] = "log-level=error" + (":strict-cbr=1" if rate_control == "CBR" else "")
    return options


def frame_rate(fps):
    """29.97 -> 30000/1001, so the picture never drifts from the sound."""
    ntsc = Fraction(round(fps * 1001 / 1000) * 1000, 1001)
    return ntsc if abs(float(ntsc) - fps) < 0.005 else Fraction(fps).limit_denominator(1000)


def can_open(encoder, width, height, pix_fmt, rate, options):
    """Tries the encoder before writing anything: no NVIDIA card or no AV1 support shows up here."""
    try:
        ctx = av.codec.CodecContext.create(encoder, "w")
        ctx.width, ctx.height, ctx.pix_fmt = width, height, pix_fmt
        ctx.time_base, ctx.framerate, ctx.options = 1 / rate, rate, dict(options)
        ctx.open()
        return True
    except Exception as e:
        logging.warning("[SpaceGremlin] %s is not available: %s", encoder, e)
        return False


def audio_chunks(audio, duration, sample_format):
    """The sound at 48 kHz, cut at the end of the picture, as (start in seconds, frame)."""
    wave = audio["waveform"][0][:2].detach().cpu().float()
    source_rate = int(audio["sample_rate"])
    samples = wave[:, :max(1, round(duration * source_rate))].contiguous().numpy()
    layout = "mono" if samples.shape[0] == 1 else "stereo"
    resampler = av.AudioResampler(format=sample_format, layout=layout, rate=AUDIO_RATE)
    step = max(1, source_rate // 4)
    position = 0
    for start in [*range(0, samples.shape[1], step), None]:
        frame = None
        if start is not None:
            frame = av.AudioFrame.from_ndarray(np.ascontiguousarray(samples[:, start:start + step]), format="fltp", layout=layout)
            frame.sample_rate, frame.pts, frame.time_base = source_rate, start, Fraction(1, source_rate)
        for out in resampler.resample(frame):
            out.pts, out.time_base = position, Fraction(1, AUDIO_RATE)
            position += out.samples
            yield out.pts / AUDIO_RATE, out


class LiveFrames:
    """Frames as they come from the workflow (float, 0 to 1)."""

    def __init__(self, images):
        self.images, self.shape = images, tuple(images.shape)

    def read(self, index):
        """One frame as 16-bit integers."""
        frame = self.images[index].detach().cpu().float().numpy()
        return (frame.clip(0, 1) * 65535.0).round().astype(np.uint16)


class DiskFrames:
    """The same frames in 16 bits in a temporary file: 10 seconds would take 3 GB of RAM otherwise."""

    def __init__(self, frames):
        folder = os.path.join(folder_paths.get_temp_directory(), "video_output")
        os.makedirs(folder, exist_ok=True)
        self.path, self.shape = os.path.join(folder, f"frames_{uuid.uuid4().hex}.raw"), frames.shape
        try:
            with open(self.path, "wb") as f:
                for index in range(self.shape[0]):
                    frames.read(index).tofile(f)
        except BaseException:
            self.close()
            raise

    def read(self, index):
        size = int(np.prod(self.shape[1:]))
        return np.fromfile(self.path, np.uint16, size, offset=index * size * 2).reshape(self.shape[1:])

    def close(self):
        try:
            os.remove(self.path)
        except OSError:
            pass  # already gone, or still being read: ComfyUI empties its temp folder on restart


def encode(path, images, rate, audio, encoder, pix_fmt, options, tag=None, metadata=None, on_frame=None):
    count, height, width, _ = images.shape
    # 4:2:0 and 4:2:2 need even sizes: at most one row and one column are dropped.
    width, height = width - width % 2, height - height % 2
    alpha = pix_fmt.startswith("yuva")
    deep = "10le" in pix_fmt
    source = ("rgba64le" if alpha else "rgb48le") if deep else "rgb24"
    editing = encoder == "prores_ks"

    container_options = {"movflags": "use_metadata_tags" + ("" if editing else "+faststart")}
    with av.open(path, "w", format="mov" if editing else "mp4", options=container_options) as output:
        for key, value in (metadata or {}).items():
            output.metadata[key] = value
        video = output.add_stream(encoder, rate=rate)
        video.width, video.height, video.pix_fmt = width, height, pix_fmt
        video.options = dict(options)
        ctx = video.codec_context
        if tag:
            ctx.codec_tag = tag
        # BT.709, limited range: what players and Resolve expect from HD video.
        ctx.colorspace = ctx.color_primaries = ctx.color_trc = 1
        ctx.color_range = 1

        sound, chunks, pending = None, iter(()), None
        if audio is not None:
            layout = "mono" if audio["waveform"].shape[1] == 1 else "stereo"
            sound = output.add_stream("pcm_s16le" if editing else "aac", rate=AUDIO_RATE, layout=layout)
            if not editing:
                sound.bit_rate = 256_000
            chunks = audio_chunks(audio, count / float(rate), "s16" if editing else "fltp")
            pending = next(chunks, None)

        for index in range(count):
            picture = images.read(index)[:height, :width, :4 if alpha else 3]
            if not deep:
                picture = ((picture.astype(np.uint32) + 128) // 257).astype(np.uint8)
            frame = av.VideoFrame.from_ndarray(np.ascontiguousarray(picture), format=source)
            frame = frame.reformat(format=pix_fmt, dst_colorspace="ITU709", dst_color_range="MPEG")
            frame.pts, frame.time_base = index, 1 / rate
            output.mux(video.encode(frame))
            while pending is not None and pending[0] <= (index + 1) / float(rate):
                output.mux(sound.encode(pending[1]))
                pending = next(chunks, None)
            if on_frame:
                on_frame()
        output.mux(video.encode(None))
        if sound is not None:
            while pending is not None:
                output.mux(sound.encode(pending[1]))
                pending = next(chunks, None)
            output.mux(sound.encode(None))


def write(path, *encode_args, **encode_kwargs):
    try:
        encode(path, *encode_args, **encode_kwargs)
    except BaseException:
        if os.path.exists(path):
            os.remove(path)  # never leave a broken file behind
        raise


# ---------------------------------------------------------------- the clip

class Clip:
    """Frames, sound and workflow: everything needed to write the file, now or later."""

    def __init__(self, images, rate, audio, workflow):
        self.images, self.rate, self.audio, self.workflow = images, rate, audio, workflow

    def save(self, on_frame=None, *, folder, filename, mode, prores_profile, format, encoder, rate_control,
             crf, bitrate_mbps, max_bitrate_mbps, embed_workflow):
        """Final encode. Returns (path, plays in a browser, note)."""
        count, height, width, channels = self.images.shape
        note, tag, playable = "", None, False
        if mode:
            profile, pix_fmt = EDITING[prores_profile]
            if channels == 4 and profile == "4444":
                pix_fmt = "yuva444p10le"
            codec, extension = "prores_ks", ".mov"
            options = {"profile": profile, "vendor": "apl0"}
        else:
            codec, nvidia, tag, playable = PLAYBACK[format]
            pix_fmt, extension = "yuv420p", ".mp4"
            if encoder == "NVIDIA":
                options = rate_options(nvidia, rate_control, crf, bitrate_mbps, max_bitrate_mbps)
                if can_open(nvidia, width - width % 2, height - height % 2, pix_fmt, self.rate, options):
                    codec = nvidia
                else:
                    note = " - NVIDIA encoder not available, CPU used"
            options = rate_options(codec, rate_control, crf, bitrate_mbps, max_bitrate_mbps)
        tokens = {"width": width, "height": height, "fps": f"{float(self.rate):g}", "frames": count}
        path = claim_file(resolve_folder(folder), filename, extension, tokens)
        write(path, self.images, self.rate, self.audio, codec, pix_fmt, options, tag,
              self.workflow if embed_workflow else None, on_frame)
        return path, playable, note

    def preview(self, on_frame=None):
        """Quick H.264 copy in ComfyUI's temp folder, only meant to be watched in the node."""
        path = claim_file(os.path.join(folder_paths.get_temp_directory(), "video_output"), "preview_%counter%", ".mp4", {})
        write(path, self.images, self.rate, self.audio, "libx264", "yuv420p",
              {"preset": "veryfast", "crf": "18"}, on_frame=on_frame)
        return path


# Last clip of each node, for "Save this video". Kept small: each one is a large temporary file.
WAITING = OrderedDict()
WAITING_MAX = 2


def forget(node_id):
    _, clip = WAITING.pop(node_id, (None, None))
    if clip is not None:
        clip.images.close()


def saved_text(path, note):
    return f"{path} ({os.path.getsize(path) / 1_000_000:.1f} MB){note}"


def view_entry(path):
    """How the browser can fetch a file, or None when it is outside ComfyUI's folders."""
    for kind, root in (("output", folder_paths.get_output_directory()), ("temp", folder_paths.get_temp_directory())):
        root = os.path.abspath(root)
        try:
            inside = os.path.commonpath((path, root)) == root
        except ValueError:  # different drives on Windows
            inside = False
        if inside:
            subfolder = os.path.relpath(os.path.dirname(path), root)
            return {"filename": os.path.basename(path), "subfolder": "" if subfolder == "." else subfolder, "type": kind}
    return None


# ---------------------------------------------------------------------- node

class VideoOutput:
    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "video": ("IMAGE,VIDEO", {"tooltip": "Frames (IMAGE) or a VIDEO. A VIDEO brings its own frame rate and sound."}),
                "fps": ("FLOAT", {"default": 24.0, "min": 1.0, "max": 240.0, "step": 0.001, "round": 0.001,
                                  "tooltip": "Used for frames (IMAGE). A VIDEO keeps its own frame rate."}),
                "folder": ("STRING", {"default": "", "tooltip": "Empty: ComfyUI output folder. A name: subfolder of output. A full path: anywhere on the computer."}),
                "filename": ("STRING", {"default": "Video_%date:yyyy-MM-dd%_%counter%",
                                        "tooltip": "Tokens: %date:yyyy-MM-dd%, %counter%, %width%, %height%, %fps%, %frames%. Use / for subfolders. Never overwrites."}),
                "output": ("BOOLEAN", {"default": True, "label_on": "Save", "label_off": "Preview",
                                       "tooltip": "Save writes the file on every run, Preview only shows a quick copy. The Save button works in both cases and never generates again."}),
                "mode": ("BOOLEAN", {"default": False, "label_on": "Editing", "label_off": "Playback",
                                     "tooltip": "Playback: light MP4 to watch or share. Editing: ProRes MOV with PCM sound, for DaVinci Resolve."}),
                "prores_profile": (list(EDITING), {"default": "ProRes 422 HQ"}),
                "format": (list(PLAYBACK), {"default": "MP4 H.264", "tooltip": "H.264 plays everywhere. H.265 and AV1 are lighter but need a recent player."}),
                "encoder": (["NVIDIA", "CPU"], {"default": "NVIDIA", "tooltip": "NVIDIA is faster, CPU is a bit better at the same size. Falls back to CPU if the card cannot do it."}),
                "rate_control": (["CRF", "VBR", "CBR"], {"default": "CRF", "tooltip": "CRF: constant quality. VBR: average bitrate with a peak. CBR: fixed bitrate."}),
                "crf": ("INT", {"default": 18, "min": 0, "max": 51, "tooltip": "Lower is better and heavier. 18 is visually clean in H.264."}),
                "bitrate_mbps": ("FLOAT", {"default": 20.0, "min": 0.1, "max": 400.0, "step": 0.5, "round": 0.1, "tooltip": "Average (VBR) or fixed (CBR) bitrate, in Mbps."}),
                "max_bitrate_mbps": ("FLOAT", {"default": 40.0, "min": 0.1, "max": 800.0, "step": 0.5, "round": 0.1, "tooltip": "Peak bitrate in VBR, in Mbps. Not used by the CPU AV1 encoder."}),
                "embed_workflow": ("BOOLEAN", {"default": True, "tooltip": "Stores the workflow and prompts in the file, so it can be dropped back into ComfyUI. Turn off to keep them private when sharing."}),
            },
            "optional": {"audio": ("AUDIO", {"tooltip": "Replaces the sound of a VIDEO input. Cut at the end of the picture."})},
            "hidden": {"prompt": "PROMPT", "extra_pnginfo": "EXTRA_PNGINFO", "unique_id": "UNIQUE_ID"},
        }

    RETURN_TYPES = ()
    FUNCTION = "run"
    OUTPUT_NODE = True
    CATEGORY = "SpaceGremlin/Video"
    DESCRIPTION = "Saves or previews a video, for playback (MP4) or editing (ProRes MOV)."

    @classmethod
    def IS_CHANGED(cls, **_):
        return float("nan")  # every run writes its file

    def run(self, video, fps, output, audio=None, prompt=None, extra_pnginfo=None, unique_id=None, **settings):
        if hasattr(video, "get_components"):
            parts = video.get_components()
            images, rate = parts.images, Fraction(parts.frame_rate)
            audio = audio if audio is not None else parts.audio
        else:
            images, rate = video, frame_rate(fps)
        if audio is not None and audio["waveform"].numel() == 0:
            audio = None
        workflow = {}
        if not args.disable_metadata:
            if prompt is not None:
                workflow["prompt"] = json.dumps(prompt)
            workflow.update({key: json.dumps(value) for key, value in (extra_pnginfo or {}).items()})

        forget(unique_id)
        frames, token = LiveFrames(images), None
        try:
            frames = DiskFrames(frames)
            token = uuid.uuid4().hex
        except OSError as e:
            logging.warning("[SpaceGremlin] Video Output: no room to keep the frames, Save this video is off: %s", e)
        clip = Clip(frames, rate, audio, workflow)
        if token:
            WAITING[unique_id] = (token, clip)
            while len(WAITING) > WAITING_MAX:
                forget(next(iter(WAITING)))
        bar = comfy.utils.ProgressBar(images.shape[0])

        def on_frame():
            comfy.model_management.throw_exception_if_processing_interrupted()
            bar.update(1)

        ui = {"animated": (True,)}
        if output:
            path, playable, note = clip.save(on_frame, **settings)
            shown = view_entry(path) if playable else None
            ui["video_output"] = [{"token": token, "saved": saved_text(path, note)}]
        else:
            shown = None
            ui["video_output"] = [{"token": token}]
        # Formats or folders the browser cannot read are shown through the quick copy.
        ui["images"] = [shown or view_entry(clip.preview(on_frame))]
        return {"ui": ui}


# ------------------------------------------------------------------- routes

@PromptServer.instance.routes.post("/spacegremlin/video_output/save")
async def save_waiting(request):
    data = await request.json()
    clip = next((clip for token, clip in WAITING.values() if token == data.get("token")), None)
    if clip is None:
        return web.json_response({"error": "This video is no longer available. Run the workflow again."}, status=404)
    try:
        settings = {name: data["settings"][name] for name in SETTINGS}
        path, _, note = await asyncio.to_thread(clip.save, None, **settings)
    except Exception as e:
        logging.exception("[SpaceGremlin] Video Output: save failed")
        return web.json_response({"error": f"Save failed: {e}"}, status=500)
    return web.json_response({"saved": saved_text(path, note)})


def picker_command(start):
    if shutil.which("kdialog") and ("KDE" in os.environ.get("XDG_CURRENT_DESKTOP", "") or not shutil.which("zenity")):
        return ["kdialog", "--getexistingdirectory", start]
    if shutil.which("zenity"):
        return ["zenity", "--file-selection", "--directory", f"--filename={start}/"]
    code = ("import sys,tkinter as t;from tkinter import filedialog as f;r=t.Tk();r.withdraw();"
            "r.attributes('-topmost',True);print(f.askdirectory(initialdir=sys.argv[1]))")
    return [sys.executable, "-c", code, start]


@PromptServer.instance.routes.post("/spacegremlin/video_output/pick_folder")
async def pick_folder(request):
    # The dialog opens on the computer that runs ComfyUI: only useful from that same computer.
    if request.remote not in ("127.0.0.1", "::1"):
        return web.json_response({"error": "Only available on the computer running ComfyUI. Type the path instead."}, status=403)
    start = resolve_folder((await request.json()).get("folder", ""))
    if not os.path.isdir(start):
        start = folder_paths.get_output_directory()
    try:
        process = await asyncio.create_subprocess_exec(
            *picker_command(start), stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
        out, err = await process.communicate()
    except OSError as e:
        return web.json_response({"error": f"No folder dialog available ({e}). Type the path instead."}, status=500)
    folder = out.decode(errors="replace").strip()
    if not folder and process.returncode and err.strip():
        logging.warning("[SpaceGremlin] folder dialog: %s", err.decode(errors="replace").strip()[-300:])
        return web.json_response({"error": "The folder dialog did not open. Type the path instead."}, status=500)
    return web.json_response({"folder": folder})


NODE_CLASS_MAPPINGS = {"SpaceGremlinVideoOutput": VideoOutput}
NODE_DISPLAY_NAME_MAPPINGS = {"SpaceGremlinVideoOutput": "Video Output (SpaceGremlin)"}
