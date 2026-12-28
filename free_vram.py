"""Free VRAM: passes anything through and clears the graphics memory on the way."""

import gc
import logging

import comfy.model_management as mm
from comfy_api.latest import io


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
            ],
            outputs=[io.MatchType.Output(template=same_type, display_name="output")],
        )

    @classmethod
    def execute(cls, input, unload_models) -> io.NodeOutput:
        before = mm.get_free_memory()
        if unload_models:
            mm.unload_all_models()
        gc.collect()
        mm.soft_empty_cache()
        after = mm.get_free_memory()
        logging.info("[SpaceGremlin] Free VRAM: %.1f GB -> %.1f GB available", before / 1024**3, after / 1024**3)
        return io.NodeOutput(input)


NODE_CLASS_MAPPINGS = {"SpaceGremlinFreeVRAM": SpaceGremlinFreeVRAM}
NODE_DISPLAY_NAME_MAPPINGS = {"SpaceGremlinFreeVRAM": "Free VRAM (SpaceGremlin)"}
