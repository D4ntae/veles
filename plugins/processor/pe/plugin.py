from buildtools.errors import VelesError
from buildtools.plugins import (
    Condition,
    ConfigField,
    ConfigSchema,
    ConfigureContext,
    FieldUI,
    FlagDefine,
    PluginPlan,
    ProcessorPlugin,
    StringDefine,
)


class PEProcessorPlugin(ProcessorPlugin):
    supported_payload_types = ("pe",)

    def schema(self) -> ConfigSchema:
        return ConfigSchema(
            (
                ConfigField(
                    key="processor.pe.use_export",
                    value_type=bool,
                    description="Use an exported function as the payload entry point",
                    default=False,
                    cli_flag="pe-use-export",
                    c_projection=FlagDefine({True: "PE_USE_EXPORT"}),
                    ui=FieldUI(label="Use exported function"),
                ),
                ConfigField(
                    key="processor.pe.export_name",
                    value_type=str,
                    description="Name of the exported function to use as the entry point",
                    default=None,
                    cli_flag="pe-export-name",
                    c_projection=StringDefine("PE_EXPORT_NAME"),
                    ui=FieldUI(
                        label="Export name",
                        placeholder="Run",
                        visible_when=Condition(
                            "processor.pe.use_export", "equals", True
                        ),
                        required_when=Condition(
                            "processor.pe.use_export", "equals", True
                        ),
                    ),
                ),
            )
        )

    def configure(self, ctx: ConfigureContext) -> PluginPlan:
        if ctx.config.get("processor.pe.use_export", bool):
            export_name = ctx.config.get("processor.pe.export_name", str)
            if not export_name or not export_name.strip():
                raise VelesError(
                    "processor.pe.export_name is required when use_export is enabled"
                )
        return PluginPlan()


PLUGIN = PEProcessorPlugin()
