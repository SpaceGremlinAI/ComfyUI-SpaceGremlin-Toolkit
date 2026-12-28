"""Ref + First Last Optimizer: one image rack, two modes.

This node does no image work of its own: it hands the rack to RefImageOptimizer or FirstLastOptimizer,
so its results are always the same as theirs.
"""

import json

from comfy_execution.graph_utils import ExecutionBlocker

from .first_last_optimizer import FirstLastOptimizer
from .ref_image_optimizer import MAX_REFS, RefImageOptimizer

NAME = "Ref + First Last Optimizer"


def chosen_frames(rack):
    """The rack images marked First and Last, in the format FirstLastOptimizer expects."""
    try:
        items = json.loads(rack) if rack else []
        frames = {item["frame"]: item for item in items if item.get("frame") in ("first", "last")}
    except (TypeError, ValueError, KeyError, AttributeError):
        raise ValueError(f"{NAME}: unreadable rack content.")
    return json.dumps(frames)


class ImageOptimizer:
    @classmethod
    def INPUT_TYPES(cls):
        ref = RefImageOptimizer.INPUT_TYPES()["required"]
        frame = FirstLastOptimizer.INPUT_TYPES()["required"]
        return {
            "required": {
                "first_last": ("BOOLEAN", {"default": False, "label_on": "First / Last", "label_off": "References", "socketless": True,
                                           "tooltip": "Each mode keeps its own selection. The is_first_last output can drive Switch nodes."}),
                "max_refs": ref["max_refs"],
                "longest_side": ref["longest_side"],
                "megapixels": frame["megapixels"],
                "multiple": ref["multiple"],
                "method": ref["method"],
                "remove_background": ref["remove_background"],
                "rmbg_model": ref["rmbg_model"],
                "sensitivity": ref["sensitivity"],
                "process_res": ref["process_res"],
                "rack": ("SPACEGREMLIN_IMAGE_RACK", {"socketless": True}),
            }
        }

    # First and Last share the outputs of the first two references.
    RETURN_TYPES = RefImageOptimizer.RETURN_TYPES + ("INT", "INT", "BOOLEAN")
    RETURN_NAMES = ("list", "First / Ref_1", "Last / Ref_2",
                    *(f"Ref_{i}" for i in range(3, MAX_REFS + 1)), "FL2VA width", "FL2VA height", "is_first_last")
    OUTPUT_IS_LIST = RefImageOptimizer.OUTPUT_IS_LIST + (False,) * 3
    FUNCTION = "run"
    CATEGORY = "SpaceGremlin/Image"
    DESCRIPTION = "One image rack for both references and first / last frames, with a switch between the two."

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

    def run(self, first_last, max_refs, longest_side, megapixels, multiple, method, remove_background,
            rmbg_model, sensitivity, process_res, rack):
        if first_last:
            first, last, width, height = FirstLastOptimizer().run(megapixels, method, multiple, chosen_frames(rack))
            images = [image for image in (first, last) if image is not None]
            return (images, first, last, *[None] * (MAX_REFS - 2), width, height, True)
        refs = RefImageOptimizer().run(max_refs, longest_side, multiple, method, remove_background,
                                       rmbg_model, sensitivity, process_res, rack)
        no_size = ExecutionBlocker(f"{NAME}: FL2VA width and height only exist in First / Last mode.")
        return (*refs, no_size, no_size, False)


NODE_CLASS_MAPPINGS = {"SpaceGremlinImageOptimizer": ImageOptimizer}
NODE_DISPLAY_NAME_MAPPINGS = {"SpaceGremlinImageOptimizer": "Ref + First Last Optimizer (SpaceGremlin)"}
