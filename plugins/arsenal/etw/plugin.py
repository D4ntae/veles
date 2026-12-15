from buildtools.plugins import (
    ConfigField,
    ConfigSchema,
    EnumDefine,
    Hook,
    Plugin,
    PluginPlan,
)


class EtwPlugin(Plugin):
    def schema(self) -> ConfigSchema:
        return ConfigSchema(
            (
                ConfigField(
                    key="arsenal.etw.mode",
                    value_type=str,
                    description="ETW bypass strategy",
                    default="none",
                    cli_flag="remove-etw",
                    choices={
                        "patch": "Patch ETW exports",
                        "patchless": "Use hardware breakpoints",
                        "none": "Disabled",
                    },
                    c_projection=EnumDefine(
                        "ETW",
                        {
                            "patch": 0,
                            "patchless": 1,
                            "none": 2,
                        },
                    ),
                ),
            )
        )

    def configure(self, ctx) -> PluginPlan:
        return PluginPlan(
            hooks=(Hook("after_initialize", "etw_initialize_hook", order=10),)
        )


PLUGIN = EtwPlugin()
