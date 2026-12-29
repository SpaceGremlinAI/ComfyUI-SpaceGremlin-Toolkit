"""Free VRAM: passes anything through and clears the graphics memory on the way. Can also empty the RAM."""

import ctypes
import gc
import logging
import sys

import comfy.model_management as mm
from comfy_api.latest import io
from server import PromptServer


def return_ram_to_system():
    """Python keeps freed memory for itself; on Linux, glibc can hand it back."""
    if sys.platform.startswith("linux"):
        try:
            ctypes.CDLL("libc.so.6").malloc_trim(0)
        except (OSError, AttributeError):
            pass


class SpaceGremlinFreeVRAM(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        same_type = io.MatchType.Template("value")
        return io.Schema(
            node_id="SpaceGremlinFreeVRAM",
            display_name="Free VRAM (SpaceGremlin)",
            category="SpaceGremlin/Utils",
            description="Place it on a link, right before a step that needs a lot of VRAM (VAE decode, upscale).",
            inputs=[
                io.MatchType.Input("input", template=same_type),
                io.Boolean.Input("unload_models", default=True, tooltip=(
                    "On: also moves the loaded models out of VRAM. They are loaded again when needed. "
                    "Off: only releases the memory nothing uses anymore.")),
                io.Boolean.Input("free_ram_after_run", default=False, tooltip=(
                    "Empties the RAM once the run is finished: models and cached results. "
                    "The next run is slower, since everything is loaded again.")),
            ],
            outputs=[io.MatchType.Output(template=same_type, display_name="output")],
        )

    @classmethod
    def execute(cls, input, unload_models, free_ram_after_run=False) -> io.NodeOutput:
        before = mm.get_free_memory()
        if unload_models:
            mm.unload_all_models()
        gc.collect()
        mm.soft_empty_cache()
        return_ram_to_system()
        if free_ram_after_run:
            # Same as ComfyUI's own "Unload Models and Execution Cache": done between two runs, never during one.
            PromptServer.instance.prompt_queue.set_flag("free_memory", True)
        after = mm.get_free_memory()
        logging.info("[SpaceGremlin] Free VRAM: %.1f GB -> %.1f GB available", before / 1024**3, after / 1024**3)
        return io.NodeOutput(input)


NODE_CLASS_MAPPINGS = {"SpaceGremlinFreeVRAM": SpaceGremlinFreeVRAM}
NODE_DISPLAY_NAME_MAPPINGS = {"SpaceGremlinFreeVRAM": "Free VRAM (SpaceGremlin)"}
