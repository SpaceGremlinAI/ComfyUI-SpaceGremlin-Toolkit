"""LoRA Loader: a reorderable list of LoRAs, everything visible on the node, no settings panel."""

import json

import folder_paths
import nodes as comfy_nodes


def read_state(loras):
    """(node switched on, rows). A row is {name, trigger, separator, strength, model, clip}."""
    try:
        state = json.loads(loras) if loras else {}
        return bool(state.get("enabled", True)), [row for row in state.get("rows", []) if row.get("name")]
    except (TypeError, ValueError, AttributeError):
        raise ValueError("LoRA Loader: unreadable LoRA list.")


def active_rows(loras):
    enabled, rows = read_state(loras)
    return [row for row in rows if row.get("model", True) or row.get("clip", False)] if enabled else []


def join_triggers(rows):
    """Every trigger carries its own separator, the last one too: the result goes right before a prompt."""
    text = ""
    for row in rows:
        trigger = (row.get("trigger") or "").strip()
        if not trigger:
            continue
        separator = row.get("separator", ",").replace("\\n", "\n")
        text += trigger + separator + ("" if separator[-1:].isspace() else " ")
    return text


class LoraLoaderList:
    def __init__(self):
        self.loader = comfy_nodes.LoraLoader()

    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "model": ("MODEL",),
                "loras": ("SPACEGREMLIN_LORAS", {"socketless": True, "files": folder_paths.get_filename_list("loras")}),
            },
            "optional": {
                "clip": ("CLIP", {"tooltip": "Only needed for LoRAs with the CLIP switch on."}),
            },
        }

    RETURN_TYPES = ("MODEL", "CLIP", "STRING")
    RETURN_NAMES = ("model", "clip", "triggers")
    FUNCTION = "run"
    CATEGORY = "SpaceGremlin/Loaders"
    DESCRIPTION = "Applies a list of LoRAs in order and joins their trigger words."

    @classmethod
    def VALIDATE_INPUTS(cls, loras):
        try:
            rows = active_rows(loras)
        except ValueError as e:
            return str(e)
        missing = [row["name"] for row in rows if folder_paths.get_full_path("loras", row["name"]) is None]
        return "LoRA Loader: file not found: " + ", ".join(missing) if missing else True

    def run(self, model, loras, clip=None):
        rows = active_rows(loras)
        for row in rows:
            strength = float(row.get("strength", 1.0))
            on_model = strength if row.get("model", True) else 0.0
            on_clip = strength if row.get("clip", False) else 0.0
            if on_clip and clip is None:
                raise ValueError(f"LoRA Loader: the CLIP switch is on for {row['name']}, but no clip is connected.")
            model, clip = self.loader.load_lora(model, clip, row["name"], on_model, on_clip)
        return (model, clip, join_triggers(rows))


NODE_CLASS_MAPPINGS = {"SpaceGremlinLoraLoader": LoraLoaderList}
NODE_DISPLAY_NAME_MAPPINGS = {"SpaceGremlinLoraLoader": "LoRA Loader (SpaceGremlin)"}
