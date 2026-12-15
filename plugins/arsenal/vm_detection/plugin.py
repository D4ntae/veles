from buildtools.plugins import (
    ConfigField,
    ConfigSchema,
    EnumDefine,
    Hook,
    Plugin,
    PluginPlan,
)


class VmdetectionPlugin(Plugin):
    def schema(self) -> ConfigSchema:
        return ConfigSchema(
            (
                ConfigField(
                    key="arsenal.vmdetection.mode",
                    value_type=str,
                    description="vmdetection strategy",
                    default="none",
                    cli_flag="detect-vms",
                    choices={
                        "specs": "Detect virtual environments based on machine specs (CPU, RAM etc.)",
                        "mouse": "Detect virtual environments based on human-like mouse movements",
                        "none": "Disabled",
                    },
                    c_projection=EnumDefine(
                        "VMDETECTION",
                        {
                            "specs": 0,
                            "mouse": 1,
                            "none": 2,
                        },
                    ),
                ),
            )
        )

    def configure(self, ctx) -> PluginPlan:
        if ctx.config.get("arsenal.vmdetection.mode", str) == "none":
            return PluginPlan()
        return PluginPlan(
            hooks=(Hook("after_initialize", "vm_detection_hook", order=-10),)
        )


PLUGIN = VmdetectionPlugin()
