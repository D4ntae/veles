from buildtools.plugins import (
    CDefine,
    Condition,
    ConfigField,
    ConfigSchema,
    EnumDefine,
    FieldUI,
    Hook,
    Plugin,
    PluginPlan,
    StringDefine,
)

# Ntdll routines used to obtain a pristine image that are not part of the
# core registry. Their djb2 hashes are computed here instead of hardcoding
# them, mirroring include/lib/hashing.h.
SYSCALL_ROUTINES = (
    "NtOpenSection",
    "NtCreateFile",
    "NtUnmapViewOfSection",
    "NtFlushInstructionCache",
)

DEFAULT_DISK_PATH = r"C:\Windows\System32\ntdll.dll"


def _djb2_hash(name: str) -> int:
    """Match the runtime djb2A() export hashing used by the loader."""
    value = 0x1337
    for character in name:
        code = ord(character)
        if "A" <= character <= "Z":
            code += 32
        value = ((value << 5) + value + code) & 0xFFFFFFFFFFFFFFFF
    return value


def _validate_path(value: str) -> None:
    if not value:
        raise ValueError("must not be empty")
    if "\0" in value:
        raise ValueError("must not contain a NUL character")


def generate_defines(config) -> tuple[CDefine, ...]:
    # The ULL suffix keeps the generated literal unsigned; some djb2 values
    # exceed the signed 64-bit range and the build treats warnings as errors.
    return tuple(
        CDefine(f"UNHOOKING_{name.upper()}_HASH", f"{_djb2_hash(name)}ULL")
        for name in SYSCALL_ROUTINES
    )


class UnhookingPlugin(Plugin):
    def schema(self) -> ConfigSchema:
        return ConfigSchema(
            (
                ConfigField(
                    key="arsenal.unhooking.mode",
                    value_type=str,
                    description="Source of the clean ntdll image used to restore syscall stubs",
                    default="none",
                    cli_flag="unhook-ntdll",
                    choices={
                        "known_dlls": "Map the pristine ntdll section object from \\KnownDlls",
                        "disk": "Map ntdll from a file on disk",
                        "none": "Disabled",
                    },
                    c_projection=EnumDefine(
                        "UNHOOKING",
                        {
                            "known_dlls": 0,
                            "disk": 1,
                            "none": 2,
                        },
                    ),
                ),
                ConfigField(
                    key="arsenal.unhooking.path",
                    value_type=str,
                    description="ntdll.dll path mapped by the disk mode",
                    default=DEFAULT_DISK_PATH,
                    cli_flag="unhook-ntdll-path",
                    validator=_validate_path,
                    ui=FieldUI(
                        label="ntdll.dll path",
                        visible_when=Condition(
                            "arsenal.unhooking.mode", "equals", "disk"
                        ),
                    ),
                    c_projection=StringDefine("UNHOOKING_PATH"),
                ),
            )
        )

    def configure(self, ctx) -> PluginPlan:
        # Hash defines are always emitted so the compiled source stays valid
        # in every mode; the hook itself is only registered when enabled.
        defines = generate_defines(ctx.config)
        if ctx.config.get("arsenal.unhooking.mode", str) == "none":
            return PluginPlan(defines=defines)
        return PluginPlan(
            defines=defines,
            hooks=(Hook("after_initialize", "unhooking_initialize_hook", order=-100),),
        )


PLUGIN = UnhookingPlugin()
