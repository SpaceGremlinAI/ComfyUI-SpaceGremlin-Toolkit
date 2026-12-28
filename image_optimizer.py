"""Ref + First Last Optimizer: one image rack, two modes, and the video settings that go with them.

This node does no image work of its own: it hands the rack to RefImageOptimizer or FirstLastOptimizer,
so its results are always the same as theirs. The video size comes from the aspect ratio in References
mode, and from the first image in First / Last mode.
"""

import json
import math

from aiohttp import web
from PIL import Image

from server import PromptServer

from .first_last_optimizer import FirstLastOptimizer, best_size, read_slots
from .ref_image_optimizer import MAX_REFS, RefImageOptimizer

NAME = "Ref + First Last Optimizer"
ASPECT_RATIOS = {
    "1:1 (Square)": (1, 1),
    "2:3 (Portrait Photo)": (2, 3),
    "3:2 (Photo)": (3, 2),
    "3:4 (Portrait Standard)": (3, 4),
    "4:3 (Standard)": (4, 3),
    "9:16 (Portrait Widescreen)": (9, 16),
    "16:9 (Widescreen)": (16, 9),
    "21:9 (Ultrawide)": (21, 9),
}


def ratio_size(aspect_ratio, megapixels, multiple):
    """Same calculation as ComfyUI's Resolution Selector."""
    w, h = ASPECT_RATIOS[aspect_ratio]
    scale = math.sqrt(megapixels * 1024 * 1024 / (w * h))
    return tuple(max(multiple, round(side * scale / multiple) * multiple) for side in (w, h))


def frame_count(seconds):
    """Frames at 24 fps, rounded up to the lengths MiniMax H3 accepts (5, 22, 39... 124...)."""
    frames = max(5, round(seconds * 24))
    return frames + (5 - frames % 17) % 17


def chosen_frames(rack):
    """The rack images marked First and Last, in the format FirstLastOptimizer expects."""
    try:
        items = json.loads(rack) if rack else []
        frames = {item["frame"]: item for item in items if item.get("frame") in ("first", "last")}
    except (TypeError, ValueError, KeyError, AttributeError):
        raise ValueError(f"{NAME}: unreadable rack content.")
    return json.dumps(frames)


def frame_size(rack, megapixels, multiple):
    """Video size in First / Last mode, reading only the image header. None without an image."""
    slots = read_slots(chosen_frames(rack))
    path = slots["first"] or slots["last"]
    if path is None:
        return None
    with Image.open(path) as img:
        w, h = img.size
        if img.getexif().get(0x0112) in (5, 6, 7, 8):  # photo stored on its side
            w, h = h, w
    return best_size(w, h, megapixels, multiple)


class ImageOptimizer:
    @classmethod
    def INPUT_TYPES(cls):
        ref = RefImageOptimizer.INPUT_TYPES()["required"]
        return {
            "required": {
                "first_last": ("BOOLEAN", {"default": False, "label_on": "First / Last", "label_off": "References", "socketless": True,
                                           "tooltip": "Each mode keeps its own selection. The is_first_last output can drive Switch nodes."}),
                "aspect_ratio": (list(ASPECT_RATIOS), {"default": "16:9 (Widescreen)",
                                                       "tooltip": "Video format in References mode. In First / Last mode it comes from the first image."}),
                "megapixels": ("FLOAT", {"default": 0.97, "min": 0.1, "max": 16.0, "step": 0.01, "round": 0.01,
                                         "tooltip": "Video size. References: closest size, like the Resolution Selector. First / Last: upper limit, never exceeded."}),
                "multiple": ref["multiple"],
                "duration": ("FLOAT", {"default": 5.0, "min": 0.1, "max": 600.0, "step": 0.1, "round": 0.01,
                                       "tooltip": "In seconds. The output is the frame count at 24 fps, on MiniMax H3's 17k + 5 grid."}),
                "max_refs": ref["max_refs"],
                "longest_side": ref["longest_side"],
                "method": ref["method"],
                "remove_background": ref["remove_background"],
                "rmbg_model": ref["rmbg_model"],
                "sensitivity": ref["sensitivity"],
                "process_res": ref["process_res"],
                "rack": ("SPACEGREMLIN_IMAGE_RACK", {"socketless": True}),
            }
        }

    # First and Last share the outputs of the first two references.
    RETURN_TYPES = RefImageOptimizer.RETURN_TYPES + ("INT", "INT", "BOOLEAN", "INT")
    RETURN_NAMES = ("list", "First / Ref_1", "Last / Ref_2",
                    *(f"Ref_{i}" for i in range(3, MAX_REFS + 1)), "width", "height", "is_first_last", "duration (frames)")
    OUTPUT_IS_LIST = RefImageOptimizer.OUTPUT_IS_LIST + (False,) * 4
    FUNCTION = "run"
    CATEGORY = "SpaceGremlin/Image"
    DESCRIPTION = "One image rack for both references and first / last frames, with the video size and duration."

    @classmethod
    def VALIDATE_INPUTS(cls, first_last, rack):
        if not first_last:
            return RefImageOptimizer.VALIDATE_INPUTS(rack)
        try:
            frames = chosen_frames(rack)
        except ValueError as e:
            return str(e)
        return FirstLastOptimizer.VALIDATE_INPUTS(frames) if json.loads(frames) else f"{NAME}: no First or Last image selected."

    @classmethod
    def IS_CHANGED(cls, first_last, rack, max_refs=MAX_REFS, **_):
        return FirstLastOptimizer.IS_CHANGED(chosen_frames(rack)) if first_last else RefImageOptimizer.IS_CHANGED(rack, max_refs)

    def run(self, first_last, aspect_ratio, megapixels, multiple, duration, max_refs, longest_side, method,
            remove_background, rmbg_model, sensitivity, process_res, rack):
        if first_last:
            first, last, width, height = FirstLastOptimizer().run(megapixels, method, multiple, chosen_frames(rack))
            images = [image for image in (first, last) if image is not None]
            return (images, first, last, *[None] * (MAX_REFS - 2), width, height, True, frame_count(duration))
        refs = RefImageOptimizer().run(max_refs, longest_side, multiple, method, remove_background,
                                       rmbg_model, sensitivity, process_res, rack)
        return (*refs, *ratio_size(aspect_ratio, megapixels, multiple), False, frame_count(duration))


@PromptServer.instance.routes.post("/spacegremlin/image_optimizer/size")
async def video_size(request):
    """Size shown on the node, computed by the same functions as the run."""
    data = await request.json()
    try:
        megapixels, multiple = float(data["megapixels"]), int(data["multiple"])
        if data["first_last"]:
            size = frame_size(data["rack"], megapixels, multiple)
        else:
            size = ratio_size(data["aspect_ratio"], megapixels, multiple)
    except (KeyError, TypeError, ValueError, OSError, ZeroDivisionError):
        size = None
    return web.json_response({"size": size})


NODE_CLASS_MAPPINGS = {"SpaceGremlinImageOptimizer": ImageOptimizer}
NODE_DISPLAY_NAME_MAPPINGS = {"SpaceGremlinImageOptimizer": "Ref + First Last Optimizer (SpaceGremlin)"}
