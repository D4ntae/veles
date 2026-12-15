from buildtools.plugins import (
    ConfigField,
    ConfigSchema,
    EnumDefine,
    Hook,
    Plugin,
    PluginPlan,
)


class AmsiPlugin(Plugin):
    def schema(self) -> ConfigSchema:
        return ConfigSchema(
            (
                ConfigField(
                    key="arsenal.amsi.mode",
                    value_type=str,
                    description="AMSI bypass strategy",
                    default="none",
                    cli_flag="remove-amsi",
                    choices={
                        "patch": "Patch the AMSI scan export",
                        "patchless": "Use a hardware breakpoint",
                        "none": "Disabled",
                    },
                    c_projection=EnumDefine(
                        "AMSI",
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
            hooks=(Hook("after_initialize", "amsi_initialize_hook", order=20),)
        )


PLUGIN = AmsiPlugin()
