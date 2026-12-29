from .space_gremlin_nodes import NODE_CLASS_MAPPINGS, NODE_DISPLAY_NAME_MAPPINGS
from . import dual_prompt, first_last_optimizer, free_vram, image_optimizer, lora_loader, ref_image_optimizer, switch, video_output

for _module in (ref_image_optimizer, first_last_optimizer, image_optimizer, video_output, lora_loader, switch, free_vram, dual_prompt):
    NODE_CLASS_MAPPINGS.update(_module.NODE_CLASS_MAPPINGS)
    NODE_DISPLAY_NAME_MAPPINGS.update(_module.NODE_DISPLAY_NAME_MAPPINGS)

# Indique à ComfyUI qu'il y a un dossier 'web' à charger pour le JS frontend
WEB_DIRECTORY = "./web"

__all__ = ["NODE_CLASS_MAPPINGS", "NODE_DISPLAY_NAME_MAPPINGS", "WEB_DIRECTORY"]