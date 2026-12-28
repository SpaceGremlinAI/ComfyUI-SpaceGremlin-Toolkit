"""Switch: two inputs of any type, one boolean. Only the chosen side is computed."""

from comfy_api.latest import io


class SpaceGremlinSwitch(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        # Both inputs and the output share one type, taken from whatever is connected first.
        same_type = io.MatchType.Template("value")
        return io.Schema(
            node_id="SpaceGremlinSwitch",
            display_name="Switch (SpaceGremlin)",
            category="SpaceGremlin/Logic",
            description="Passes on_true or on_false, for any type. The other side is not computed at all.",
            inputs=[
                io.MatchType.Input("on_true", template=same_type, lazy=True, optional=True),
                io.MatchType.Input("on_false", template=same_type, lazy=True, optional=True),
                io.Boolean.Input("switch", default=True, tooltip="Click it, or connect a Boolean to drive several switches at once."),
            ],
            outputs=[io.MatchType.Output(template=same_type, display_name="output")],
        )

    @classmethod
    def check_lazy_status(cls, switch, **sides):
        # A connected side that is not computed yet arrives as None; an unconnected one is absent.
        chosen = "on_true" if switch else "on_false"
        return [chosen] if chosen in sides and sides[chosen] is None else []

    @classmethod
    def execute(cls, switch, on_true=None, on_false=None) -> io.NodeOutput:
        return io.NodeOutput(on_true if switch else on_false)


NODE_CLASS_MAPPINGS = {"SpaceGremlinSwitch": SpaceGremlinSwitch}
NODE_DISPLAY_NAME_MAPPINGS = {"SpaceGremlinSwitch": "Switch (SpaceGremlin)"}
