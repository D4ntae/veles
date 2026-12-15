from buildtools.plugins import (
    ConfigField,
    ConfigSchema,
    EnumDefine,
    Hook,
    Plugin,
    PluginPlan,
)


class DebuggerDetectionPlugin(Plugin):
    def schema(self) -> ConfigSchema:
        return ConfigSchema(
            (
                ConfigField(
                    key="arsenal.debugger_detection.mode",
                    value_type=str,
                    description="Debugger detection strategy",
                    default="none",
                    cli_flag="debugger-detection",
                    choices={"flags": "PEB and kernel flags", "none": "Disabled"},
                    c_projection=EnumDefine(
                        "DEBUGGER_DETECTION",
                        {
                            "flags": 0,
                            "none": 1,
                        },
                    ),
                ),
            )
        )

    def configure(self, ctx) -> PluginPlan:
        if ctx.config.get("arsenal.debugger_detection.mode", str) == "none":
            return PluginPlan()
        return PluginPlan(
            hooks=(Hook("after_initialize", "debugger_detection_hook", order=-20),)
        )


PLUGIN = DebuggerDetectionPlugin()
