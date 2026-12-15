from buildtools.core import configured_pe_signing_transforms, pe_signing_schema
from buildtools.errors import VelesError
from buildtools.plugins import ConfigSchema, OutputPlan, OutputPluginPlan, Plugin

_SIGNING_PREFIX = "output.raw.signing"


class RawOutputPlugin(Plugin):
    def schema(self) -> ConfigSchema:
        return pe_signing_schema(_SIGNING_PREFIX)

    def configure(self, ctx) -> OutputPluginPlan:
        core_format = ctx.config.get("payload.format", str)
        if core_format == "shellcode" and ctx.config.get(
            f"{_SIGNING_PREFIX}.enabled", bool
        ):
            raise VelesError("PE signing is not available for shellcode cores")
        transforms = (
            configured_pe_signing_transforms(ctx.config, _SIGNING_PREFIX)
            if core_format in {"exe", "dll"}
            else ()
        )
        return OutputPluginPlan(
            output=OutputPlan(
                accepted_core_formats=("exe", "dll", "shellcode"),
                transforms=transforms,
                summary={"package": "raw"},
            )
        )


PLUGIN = RawOutputPlugin()
