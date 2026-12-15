from buildtools.errors import VelesError
from buildtools.plugins import (
    ConfigField,
    ConfigSchema,
    FieldUI,
    Hook,
    Plugin,
    PluginPlan,
)

_INSTANCE_KEY = "arsenal.command_line.value"


def _validate_command_line(value: str) -> None:
    if not value:
        raise ValueError("must not be empty")
    if "\0" in value:
        raise ValueError("must not contain a NUL character")
    if len(value.encode("utf-16-le")) + 2 > 65534:
        raise ValueError("must fit in a Windows command line")


def _instance_values(config) -> dict[str, bytes]:
    value = config.require("arsenal.command_line.value", str)
    try:
        encoded = value.encode("utf-16-le") + b"\0\0"
    except UnicodeEncodeError as exc:
        raise VelesError(f"could not encode command line as UTF-16LE: {exc}") from exc
    return {_INSTANCE_KEY: encoded}


class CommandLinePlugin(Plugin):
    def schema(self) -> ConfigSchema:
        return ConfigSchema(
            (
                ConfigField(
                    key="arsenal.command_line.value",
                    value_type=str,
                    description=(
                        "Complete command line exposed to the mapped PE, including argv[0]"
                    ),
                    cli_flag="payload-command-line",
                    validator=_validate_command_line,
                    ui=FieldUI(
                        label="Payload command line",
                        placeholder='payload.exe "argument"',
                    ),
                ),
            )
        )

    def configure(self, ctx) -> PluginPlan:
        if ctx.config.require("build.payload_type", str) != "pe":
            raise VelesError("arsenal.command_line requires build.payload_type = 'pe'")
        return PluginPlan(
            instance_values=_instance_values,
            hooks=(
                Hook("after_process", "command_line_after_process_hook", order=-100),
                Hook("after_execute", "command_line_restore_hook", order=100),
            ),
        )


PLUGIN = CommandLinePlugin()
