import random

from buildtools.plugins import (
    CDefine,
    Condition,
    ConfigField,
    ConfigSchema,
    ConfigureContext,
    EnumDefine,
    FieldUI,
    IntDefine,
    Hook,
    Plugin,
    PluginPlan,
)

IAT_POOL_CALLS = [
    "volatile DWORD _r = GetTickCount(); (void)_r;",
    "volatile DWORD _r = GetLastError(); (void)_r;",
    "volatile DWORD _r = GetVersion(); (void)_r;",
    "volatile HWND _r = GetActiveWindow(); (void)_r;",
    "volatile HWND _r = GetForegroundWindow(); (void)_r;",
    "volatile DWORD_PTR _r = (DWORD_PTR)GetProcessHeap(); (void)_r;",
    "volatile HWND _r = GetFocus(); (void)_r;",
    "volatile LCID _r = GetUserDefaultLCID(); (void)_r;",
    "volatile UINT _r = GetOEMCP(); (void)_r;",
    "volatile UINT _r = GetACP(); (void)_r;",
    "volatile ULONGLONG _r = GetTickCount64(); (void)_r;",
    "volatile SIZE_T _r = GetLargePageMinimum(); (void)_r;",
    "SYSTEMTIME _st; GetLocalTime(&_st); (void)_st.wYear;",
    "SYSTEMTIME _st; GetSystemTime(&_st); (void)_st.wYear;",
    "SYSTEM_INFO _si; GetSystemInfo(&_si); (void)_si.dwPageSize;",
    "SYSTEM_INFO _si; GetNativeSystemInfo(&_si); (void)_si.dwPageSize;",
]


def generate_defines(config):
    count = config.get("arsenal.iat_masking.count", int)
    pool = list(IAT_POOL_CALLS)
    random.SystemRandom().shuffle(pool)
    blocks = " \\\n    ".join(f"{{ {call} }}" for call in pool[:count])
    return (CDefine("IAT_MASKING_CALLS", f"\\\n    {blocks}"),)


class IatMaskingPlugin(Plugin):
    def schema(self) -> ConfigSchema:
        return ConfigSchema(
            (
                ConfigField(
                    key="arsenal.iat_masking.enabled",
                    value_type=bool,
                    description="Enable benign IAT decoy calls",
                    default=False,
                    cli_flag="iat-masking",
                    ui=FieldUI(label="Enable IAT masking"),
                    c_projection=EnumDefine(
                        "IAT_MASKING",
                        {
                            False: 0,
                            True: 1,
                        },
                    ),
                ),
                ConfigField(
                    key="arsenal.iat_masking.count",
                    value_type=int,
                    description="Number of IAT decoy calls",
                    default=10,
                    cli_flag="iat-masking-count",
                    minimum=1,
                    maximum=len(IAT_POOL_CALLS),
                    ui=FieldUI(
                        label="Decoy call count",
                        visible_when=Condition(
                            "arsenal.iat_masking.enabled", "equals", True
                        ),
                    ),
                    c_projection=IntDefine("IAT_MASKING_COUNT"),
                ),
            )
        )

    def configure(self, ctx: ConfigureContext) -> PluginPlan:
        if not ctx.config.get("arsenal.iat_masking.enabled", bool):
            return PluginPlan()
        return PluginPlan(
            defines=generate_defines(ctx.config),
            libraries=("user32.lib",),
            hooks=(Hook("after_initialize", "iat_masking_initialize_hook"),),
        )


PLUGIN = IatMaskingPlugin()
