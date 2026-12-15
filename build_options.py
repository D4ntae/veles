from pathlib import Path

from buildtools.schema import (
    CategoryUI,
    Condition,
    ConfigField,
    ConfigSchema,
    EnumDefine,
    FieldUI,
    FlagDefine,
    SchemaUI,
)

CORE_SCHEMA = ConfigSchema(
    (
        ConfigField(
            key="build.mode",
            value_type=str,
            description="Controls optimisation level, debug symbols, and _DEBUG",
            default="release",
            cli_flag="build-mode",
            choices={"release": "Release", "debug": "Debug"},
            ui=FieldUI(label="Build mode", section="build"),
        ),
        ConfigField(
            key="build.api_hashing",
            value_type=str,
            description="Controls API resolution through runtime hashing",
            default=None,
            cli_flag="api-hashing",
            choices={"all": "Hash every API call", "none": "Do not hash API calls"},
            c_projection=FlagDefine({"all": "API_HASHING_ALL"}),
            ui=FieldUI(label="API hashing", section="build"),
        ),
        ConfigField(
            key="build.syscalls",
            value_type=str,
            description="Controls how system calls are invoked",
            default=None,
            cli_flag="syscalls",
            choices={
                "normal": "Standard",
                "direct": "Direct",
                "indirect": "Indirect",
            },
            ui=FieldUI(label="System calls", section="build"),
            c_projection=EnumDefine(
                "SYSCALLS",
                {
                    "normal": 0,
                    "direct": 1,
                    "indirect": 2,
                },
            ),
        ),
        ConfigField(
            key="build.payload_type",
            value_type=str,
            description="Type of payload being loaded",
            default="pe",
            cli_flag="payload-type",
            choices={"pe": "pe", "shellcode": "Shellcode"},
            ui=FieldUI(label="Payload type", section="build"),
            c_projection=EnumDefine(
                "PAYLOAD_TYPE",
                {
                    "pe": 0,
                    "shellcode": 1,
                },
            ),
        ),
        ConfigField(
            key="build.llvm_passes",
            value_type=tuple,
            description="Ordered LLVM pass pipeline",
            default=(),
            cli_flag="llvm-passes",
            ui=FieldUI(
                label="LLVM passes", widget="ordered-multi-select", section="build"
            ),
        ),
        ConfigField(
            key="payload.format",
            value_type=str,
            description=(
                "Input format; detected from .exe, .dll, .bin, or .raw payloads"
            ),
            default=None,
            cli_flag="core-format",
            choices={
                "exe": "Windows executable",
                "dll": "Windows DLL",
                "shellcode": "Shellcode",
            },
            ui=FieldUI(label="Input format", section="delivery"),
        ),
        ConfigField(
            key="build.subsystem",
            value_type=str,
            description="Windows subsystem used for an EXE core",
            default="windows",
            cli_flag="core-subsystem",
            choices={
                "windows": "Windows (GUI)",
                "console": "Console",
            },
            ui=FieldUI(
                label="EXE subsystem",
                section="build",
                visible_when=Condition("payload.format", "equals", "exe"),
            ),
        ),
        ConfigField(
            key="build.main_thread",
            value_type=str,
            description="Controls what the loader thread does after execution",
            default="loop",
            cli_flag="main-thread",
            choices={
                "loop": "Loop forever (sleep)",
                "terminate": "Terminate the thread",
            },
            c_projection=FlagDefine({"terminate": "MAIN_THREAD_TERMINATE"}),
            ui=FieldUI(label="Main thread", section="build"),
        ),
        ConfigField(
            key="build.dll.source",
            value_type=Path,
            description="Optional source implementing the DLL entry contract",
            default=None,
            ui=FieldUI(
                label="DllMain source",
                section="build",
                format="file-upload",
                accept=".c",
                visible_when=Condition("payload.format", "equals", "dll"),
            ),
        ),
        ConfigField(
            key="build.shellcode.provider",
            value_type=str,
            description=(
                "Descriptive provider used for a requested shellcode base artifact"
            ),
            default="crystal-palace",
            choices={
                "crystal-palace": "Crystal Palace",
                "custom": "External provider package",
            },
            ui=FieldUI(
                label="Shellcode provider",
                section="build",
                visible_when=Condition("payload.format", "equals", "shellcode"),
            ),
        ),
        ConfigField(
            key="build.shellcode.definition",
            value_type=Path,
            description=(
                "External provider manifest, resolved relative to this "
                "configuration file"
            ),
            default=None,
            ui=FieldUI(
                label="Provider manifest",
                section="build",
                format="file-upload",
                visible_when=Condition("build.shellcode.provider", "equals", "custom"),
            ),
        ),
    ),
    ui=SchemaUI(
        categories=(
            CategoryUI(
                "build",
                "Build",
                "Build configuration",
                "Set the compiler target and the core options shared by every artifact.",
                "none",
                order=10,
            ),
            CategoryUI(
                "delivery",
                "Delivery",
                "Payload delivery",
                "Choose how the payload enters the loader and provide the required source.",
                "single",
                default="resource",
                order=20,
                config_path="plugins.delivery",
            ),
            CategoryUI(
                "pipeline",
                "Pipeline",
                "Transformation pipeline",
                "Arrange transformation stages in the exact order they will execute.",
                "ordered",
                default=(),
                order=30,
                config_path="plugins.pipeline",
            ),
            CategoryUI(
                "processor",
                "Processor",
                "Payload processor",
                "Choose how the decoded payload is mapped and prepared for execution.",
                "single",
                default="pe",
                order=40,
                config_path="plugins.processor",
            ),
            CategoryUI(
                "injection",
                "Injection",
                "Injection provider",
                "Select the runtime mechanism used to place the payload.",
                "single",
                default="thread",
                order=50,
                config_path="plugins.injection",
            ),
            CategoryUI(
                "arsenal",
                "Arsenal",
                "Arsenal packages",
                "Compile optional runtime capabilities into the current profile.",
                "multiple",
                default=("etw", "iat_masking"),
                order=60,
                config_path="plugins.arsenal",
            ),
            CategoryUI(
                "output",
                "Output",
                "Output artifact",
                "Choose the final package format and its output-specific settings.",
                "single",
                default="raw",
                order=70,
                config_path="plugins.output",
            ),
        )
    ),
)
