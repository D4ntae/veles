from buildtools.plugins import (
    ConfigField,
    ConfigSchema,
    EnumDefine,
    Hook,
    IntDefine,
    Plugin,
    PluginPlan,
)
from buildtools.plugins.api import HOOK_EVENTS


class SleepPlugin(Plugin):
    def schema(self) -> ConfigSchema:
        return ConfigSchema(
            (
                ConfigField(
                    key="arsenal.sleep.mode",
                    value_type=str,
                    description="Sleep implementation",
                    default="none",
                    cli_flag="sleep",
                    choices={
                        "math": "CPU-bound math sleep",
                        "apihammer": "File I/O API hammering sleep",
                        "none": "Windows Sleep",
                    },
                    c_projection=EnumDefine(
                        "SLEEP",
                        {
                            "math": 0,
                            "apihammer": 1,
                            "none": 2,
                        },
                    ),
                ),
                ConfigField(
                    key="arsenal.sleep.sleep_amount",
                    value_type=int,
                    description="Approximate sleep amount at each core hook (mode-dependent units)",
                    default=1,
                    cli_flag="sleep-amount",
                    minimum=0,
                    c_projection=IntDefine("SLEEP_AMOUNT"),
                ),
            )
        )

    def configure(self, ctx) -> PluginPlan:
        return PluginPlan(
            hooks=tuple(Hook(event, "sleep_hook") for event in HOOK_EVENTS)
        )


PLUGIN = SleepPlugin()
