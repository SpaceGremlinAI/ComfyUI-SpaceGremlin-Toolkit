"""Dual Prompt: the FL2VA prompt and the REF2VA prompt on one node, the active mode picks one."""

import json


class DualPrompt:
    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "is_first_last": ("BOOLEAN", {"forceInput": True, "tooltip": "True: FL2VA prompt. False: REF2VA prompt."}),
                "prompts": ("SPACEGREMLIN_DUAL_PROMPT", {"socketless": True}),
            }
        }

    RETURN_TYPES = ("STRING",)
    RETURN_NAMES = ("prompt",)
    FUNCTION = "run"
    CATEGORY = "SpaceGremlin/Prompt"
    DESCRIPTION = "Holds the FL2VA and REF2VA prompts and outputs the one of the active mode."

    def run(self, is_first_last, prompts):
        try:
            texts = json.loads(prompts) if prompts else {}
            return (texts.get("fl2va" if is_first_last else "ref2va") or "",)
        except (TypeError, ValueError, AttributeError):
            raise ValueError("Dual Prompt: unreadable prompts.")


NODE_CLASS_MAPPINGS = {"SpaceGremlinDualPrompt": DualPrompt}
NODE_DISPLAY_NAME_MAPPINGS = {"SpaceGremlinDualPrompt": "Dual Prompt FL2VA / REF2VA (SpaceGremlin)"}
