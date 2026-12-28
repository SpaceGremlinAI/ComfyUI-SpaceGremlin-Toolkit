"""First Last Optimizer: the first image decides the video size.

Keeps the ratio of the first image, finds the best size on the chosen multiple under the
megapixel cap, then center-trims the few extra pixels. With only a last image, that one decides.
"""

import json
import math
import os

import numpy as np
import torch
from PIL import Image

from .ref_image_optimizer import item_path, load_image, to_tensor

RESAMPLING = {
    "lanczos": Image.Resampling.LANCZOS,
    "nearest": Image.Resampling.NEAREST,
    "bicubic": Image.Resampling.BICUBIC,
}


def best_size(w, h, megapixels, multiple):
    """Size on the multiple closest to the ratio, without exceeding the cap or upscaling to reach it.

    Gives up a little area when that avoids trimming more of the image.
    """
    cap = megapixels * 1024 * 1024  # same definition as ComfyUI's Resolution Selector
    target = min(cap, w * h)
    best, best_score = (multiple, multiple), math.inf
    ideal_w = math.sqrt(target * w / h)
    for cols in range(1, int(ideal_w * 1.25) // multiple + 2):
        out_w = cols * multiple
        exact_rows = out_w * h / w / multiple
        for rows in {max(1, math.floor(exact_rows)), math.ceil(exact_rows)}:
            out_h = rows * multiple
            if out_w * out_h > cap or out_w >= w + multiple or out_h >= h + multiple:
                continue
            ratio = (out_w / out_h) / (w / h)
            cropped = 1 - min(ratio, 1 / ratio)
            score = cropped + 0.3 * abs(1 - out_w * out_h / target)
            if score < best_score:
                best, best_score = (out_w, out_h), score
    return best


def cover(image, width, height, method):
    """Fills width x height exactly without distortion: the excess is center-trimmed."""
    arr = (image[0, ..., :3].cpu().numpy() * 255.0).round().clip(0, 255).astype(np.uint8)
    img = Image.fromarray(arr)
    w, h = img.size
    if (w, h) != (width, height):
        scale = max(width / w, height / h)
        crop_w, crop_h = min(w, width / scale), min(h, height / scale)
        x, y = (w - crop_w) / 2, (h - crop_h) / 2
        img = img.resize((width, height), RESAMPLING[method], box=(x, y, x + crop_w, y + crop_h))
    return torch.from_numpy(np.array(img, dtype=np.float32) / 255.0).unsqueeze(0)


def read_slots(frames):
    """{"first": path or None, "last": path or None} from the node's two image slots."""
    try:
        state = json.loads(frames) if frames else {}
        return {slot: item_path(state[slot]) if state.get(slot) else None for slot in ("first", "last")}
    except (TypeError, ValueError, KeyError, AttributeError):
        raise ValueError("First Last Optimizer: unreadable image slots.")


class FirstLastOptimizer:
    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "megapixels": ("FLOAT", {"default": 0.4, "min": 0.1, "max": 16.0, "step": 0.1,
                                         "tooltip": "Upper limit, never exceeded. Same unit as the Resolution Selector."}),
                "method": (list(RESAMPLING), {"default": "lanczos"}),
                "multiple": ("INT", {"default": 32, "min": 8, "max": 256, "step": 8,
                             "tooltip": "Width and height will be multiples of this number. 32 for MiniMax H3."}),
                "frames": ("SPACEGREMLIN_FIRST_LAST", {"socketless": True}),
            },
            "optional": {
                "first_image": ("IMAGE", {"tooltip": "Optional: replaces the First slot when connected."}),
                "last_image": ("IMAGE", {"tooltip": "Optional: replaces the Last slot when connected."}),
            },
        }

    RETURN_TYPES = ("IMAGE", "IMAGE", "INT", "INT")
    RETURN_NAMES = ("first_frame", "last_frame", "width", "height")
    FUNCTION = "run"
    CATEGORY = "SpaceGremlin/Image"
    DESCRIPTION = "Derives the video size from the first image and prepares the first and last frames. One or two images."

    @classmethod
    def VALIDATE_INPUTS(cls, frames):
        try:
            missing = [os.path.basename(path) for path in read_slots(frames).values() if path and not os.path.isfile(path)]
        except ValueError as e:
            return str(e)
        return "First Last Optimizer: image not found: " + ", ".join(missing) if missing else True

    @classmethod
    def IS_CHANGED(cls, frames=None, **_):
        return str([(path, os.path.getmtime(path) if path and os.path.isfile(path) else 0) for path in read_slots(frames).values()])

    def run(self, megapixels, method, multiple=32, frames=None, first_image=None, last_image=None):
        slots = read_slots(frames)
        first, last = (
            wired if wired is not None else to_tensor(load_image(slots[slot])) if slots[slot] else None
            for slot, wired in (("first", first_image), ("last", last_image))
        )
        if first is None and last is None:
            raise ValueError("First Last Optimizer: add at least one image.")
        height, width = (first if first is not None else last).shape[1:3]
        width, height = best_size(width, height, megapixels, multiple)
        first, last = (None if image is None else cover(image, width, height, method) for image in (first, last))
        return (first, last, width, height)


NODE_CLASS_MAPPINGS = {"FirstLastOptimizer": FirstLastOptimizer}
NODE_DISPLAY_NAME_MAPPINGS = {"FirstLastOptimizer": "First Last Optimizer (SpaceGremlin)"}
