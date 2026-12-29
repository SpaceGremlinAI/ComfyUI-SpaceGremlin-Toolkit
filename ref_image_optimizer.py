"""Ref Image Optimizer: a reference image rack for MiniMax H3 (or any other model).

The long side always lands exactly on the chosen multiple (capped by longest_side), keeping the ratio.
The short side is then brought to the multiple, depending on the image type:
- subject (character / object): RMBG (alpha) -> tight crop -> empty space is ADDED -> white background
- scene: TRIMMED inward, no bars added
"""

import json
import os
from collections import OrderedDict

import numpy as np
import torch
from PIL import Image, ImageOps

import folder_paths
import nodes as comfy_nodes

from .space_gremlin_nodes import (
    ConditionalAlphaCrop,
    CustomTransparentPadding,
    SpaceGremlinFlattenAlpha,
)

MAX_REFS = 9
ALPHA_MIN = 8 / 255  # below this, a pixel is matting noise and must not hold back the crop
RMBG_NODE = "RMBG"  # node name in ComfyUI-RMBG (1038lab)
RMBG_FALLBACK_MODELS = ["RMBG-2.0", "INSPYRENET", "BEN", "BEN2", "BEN3"]
RESAMPLING = {
    "lanczos": Image.Resampling.LANCZOS,
    "nearest": Image.Resampling.NEAREST,
    "bicubic": Image.Resampling.BICUBIC,
}


def rmbg_models():
    """Model list, read from the installed RMBG node."""
    cls = comfy_nodes.NODE_CLASS_MAPPINGS.get(RMBG_NODE)
    try:
        return list(cls.INPUT_TYPES()["required"]["model"][0])
    except Exception:
        return RMBG_FALLBACK_MODELS


def selected_items(rack, max_refs):
    """Selected images, in rack order."""
    try:
        items = json.loads(rack) if rack else []
    except (TypeError, ValueError):
        raise ValueError("Ref Image Optimizer: unreadable rack content.")
    return [i for i in items if i.get("on")][:max_refs]


def item_path(item):
    name = os.path.join(item.get("subfolder") or "", item["name"])
    base = os.path.abspath(folder_paths.get_input_directory())
    path = os.path.abspath(os.path.join(base, name))
    if os.path.commonpath((base, path)) != base:
        raise ValueError(f"Ref Image Optimizer: path not allowed: {name}")
    return path


def load_image(path):
    """RGB image with EXIF orientation applied and transparency flattened on white."""
    with Image.open(path) as src:
        img = ImageOps.exif_transpose(src)
        if img.mode.startswith("I"):  # 16-bit PNG
            arr = np.asarray(img, dtype=np.float32) / 65535.0
            img = Image.fromarray((arr.clip(0, 1) * 255).round().astype(np.uint8))
        if "A" in img.getbands() or "transparency" in img.info:
            img = img.convert("RGBA")
            white = Image.new("RGBA", img.size, (255, 255, 255, 255))
            img = Image.alpha_composite(white, img)
        return img.convert("RGB")


def fit_size(w, h, longest, multiple):
    """Size at the exact ratio, with the long side on the multiple."""
    side = min(-(-max(w, h) // multiple) * multiple, max(multiple, longest // multiple * multiple))
    scale = side / max(w, h)
    return max(1, round(w * scale)), max(1, round(h * scale))


def fit_scene(img, longest, multiple, method):
    """Scene: the short side is center-trimmed down to the multiple."""
    w, h = (max(multiple, n) for n in fit_size(*img.size, longest, multiple))
    if (w, h) != img.size:
        img = img.resize((w, h), RESAMPLING[method])
    new_w, new_h = w // multiple * multiple, h // multiple * multiple
    x, y = (w - new_w) // 2, (h - new_h) // 2
    return img.crop((x, y, x + new_w, y + new_h))


def to_tensor(img):
    return torch.from_numpy(np.array(img, dtype=np.float32) / 255.0).unsqueeze(0)


def crop_alpha(rgba):
    """Tight crop of the empty space around the subject."""
    solid = (rgba[..., 3] > ALPHA_MIN).float()
    return ConditionalAlphaCrop().crop_by_alpha(rgba, True, True, mask=solid)[0]


def fit_subject(rgba, longest, multiple, method):
    """Subject: the short side is padded with transparency up to the multiple."""
    h, w = rgba.shape[1:3]
    new_w, new_h = fit_size(w, h, longest, multiple)
    if (new_w, new_h) != (w, h):
        arr = (rgba[0].numpy() * 255.0).round().clip(0, 255).astype(np.uint8)
        # Pillow resizes with premultiplied alpha: no fringe around the subject.
        rgba = to_tensor(Image.fromarray(arr, "RGBA").resize((new_w, new_h), RESAMPLING[method]))
    x, y = -new_w % multiple, -new_h % multiple
    # Without an explicit mask, CustomTransparentPadding would make the whole image opaque.
    return CustomTransparentPadding().add_padding(
        rgba, x // 2, x - x // 2, y // 2, y - y // 2, mask=rgba[..., 3])[0]


def on_white(rgba):
    return SpaceGremlinFlattenAlpha().process_alpha([rgba], True, "#FFFFFF")[0][0]


class RefImageOptimizer:
    # Finished cutouts: reordering the rack does not run RMBG again.
    _cutouts = OrderedDict()
    _CUTOUTS_MAX = 24
    _rmbg = None

    @classmethod
    def INPUT_TYPES(cls):
        models = rmbg_models()
        return {
            "required": {
                "max_refs": ("INT", {"default": MAX_REFS, "min": 1, "max": MAX_REFS,
                                     "tooltip": "Maximum number of selected images (9 for MiniMax H3)."}),
                "longest_side": ("INT", {"default": 1536, "min": 64, "max": 8192, "step": 8,
                                         "tooltip": "Upper limit for the longest side. Rounded down to the multiple if needed."}),
                "multiple": ("INT", {"default": 32, "min": 8, "max": 256, "step": 8,
                                     "tooltip": "Width and height will be multiples of this number. 32 for MiniMax H3."}),
                "method": (list(RESAMPLING), {"default": "lanczos"}),
                "remove_background": ("BOOLEAN", {"default": False,
                                                  "tooltip": "Cuts out images tagged Subject and puts them on white. Images tagged Scene keep their background."}),
                "rmbg_model": (models, {"default": models[0]}),
                "sensitivity": ("FLOAT", {"default": 1.0, "min": 0.0, "max": 1.0, "step": 0.01}),
                "process_res": ("INT", {"default": 1024, "min": 256, "max": 2048, "step": 128}),
                "rack": ("SPACEGREMLIN_REF_RACK", {"socketless": True}),
            }
        }

    RETURN_TYPES = ("IMAGE",) * (1 + MAX_REFS)
    RETURN_NAMES = ("list",) + tuple(f"ref_{i}" for i in range(1, MAX_REFS + 1))
    OUTPUT_IS_LIST = (True,) + (False,) * MAX_REFS
    FUNCTION = "run"
    CATEGORY = "SpaceGremlin/Image"
    DESCRIPTION = "Reference image rack: import, select, reorder, fit to a multiple and white background."

    @classmethod
    def VALIDATE_INPUTS(cls, rack):
        try:
            items = selected_items(rack, MAX_REFS)
            missing = [i["name"] for i in items if not os.path.isfile(item_path(i))]
        except (ValueError, KeyError) as e:
            return str(e)
        if not items:
            return "Ref Image Optimizer: no image selected."
        if missing:
            return "Ref Image Optimizer: image not found: " + ", ".join(missing)
        return True

    @classmethod
    def IS_CHANGED(cls, rack, max_refs=MAX_REFS, **_):
        stamps = []
        for item in selected_items(rack, max_refs):
            path = item_path(item)
            stamps.append((path, os.path.getmtime(path) if os.path.isfile(path) else 0))
        return str(stamps)

    @classmethod
    def _cutout(cls, img, model, sensitivity, process_res, unload):
        rmbg_cls = comfy_nodes.NODE_CLASS_MAPPINGS.get(RMBG_NODE)
        if rmbg_cls is None:
            raise RuntimeError("Ref Image Optimizer: ComfyUI-RMBG not found. Install it or turn off remove_background.")
        if not isinstance(cls._rmbg, rmbg_cls):
            cls._rmbg = rmbg_cls()
        # Start from the installed node's defaults, then apply our own settings.
        params = {name: spec[1]["default"]
                  for name, spec in rmbg_cls.INPUT_TYPES().get("optional", {}).items()
                  if len(spec) > 1 and "default" in spec[1]}
        params.update(sensitivity=sensitivity, process_res=process_res,
                      background="Alpha", unload_model=unload)
        out = getattr(cls._rmbg, rmbg_cls.FUNCTION)(image=to_tensor(img), model=model, **params)
        rgba = out[0].cpu()
        if rgba.shape[-1] != 4:
            raise RuntimeError("Ref Image Optimizer: RMBG did not return an alpha channel.")
        return (crop_alpha(rgba) * 255.0).round().to(torch.uint8)  # 4 times less RAM while cached

    def run(self, max_refs, longest_side, multiple, method, remove_background,
            rmbg_model, sensitivity, process_res, rack):
        refs = [(item_path(i), bool(remove_background and not i.get("decor"))) for i in selected_items(rack, max_refs)]
        cache = RefImageOptimizer._cutouts

        def key(path):
            return (path, os.path.getmtime(path), rmbg_model, sensitivity, process_res)

        cutouts, todo = {}, []
        for path in dict.fromkeys(path for path, subject in refs if subject):
            if key(path) in cache:
                cache.move_to_end(key(path))
                cutouts[path] = cache[key(path)]
            else:
                todo.append(path)
        for n, path in enumerate(todo, 1):
            # The model leaves VRAM after the last image, to make room for the video model.
            cut = self._cutout(load_image(path), rmbg_model, sensitivity, process_res, unload=n == len(todo))
            cutouts[path] = cache[key(path)] = cut
        while len(cache) > self._CUTOUTS_MAX:
            cache.popitem(last=False)

        tensors = [
            on_white(fit_subject(cutouts[path].float() / 255.0, longest_side, multiple, method)) if subject
            else to_tensor(fit_scene(load_image(path), longest_side, multiple, method))
            for path, subject in refs
        ]
        slots = tensors + [None] * (MAX_REFS - len(tensors))
        return (tensors, *slots)


NODE_CLASS_MAPPINGS = {"RefImageOptimizer": RefImageOptimizer}
NODE_DISPLAY_NAME_MAPPINGS = {"RefImageOptimizer": "Ref Image Optimizer (SpaceGremlin)"}
