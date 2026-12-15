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


class ModuleStompProcessorPlugin(ProcessorPlugin):
    supported_payload_types = ("pe",)

    def schema(self) -> ConfigSchema:
        return ConfigSchema(
            (
                ConfigField(
                    key="processor.modulestomp.dll",
                    value_type=str,
                    description="Path to sacrificial DLL",
                    cli_flag="modulestomp-dll",
                    ui=FieldUI(
                        label="DLL path",
                        format="windows-path",
                        placeholder="C:\\Windows\\System32\\version.dll",
                    ),
                    c_projection=StringDefine("SACRIFICIAL_DLL"),
                ),
                ConfigField(
                    key="processor.modulestomp.use_export",
                    value_type=bool,
                    description="Use an exported function as the payload entry point",
                    default=False,
                    cli_flag="modulestomp-use-export",
                    c_projection=FlagDefine({True: "MODULESTOMP_USE_EXPORT"}),
                    ui=FieldUI(label="Use exported function"),
                ),
                ConfigField(
                    key="processor.modulestomp.export_name",
                    value_type=str,
                    description="Name of the exported function to use as the entry point",
                    default=None,
                    cli_flag="modulestomp-export-name",
                    c_projection=StringDefine("MODULESTOMP_EXPORT_NAME"),
                    ui=FieldUI(
                        label="Export name",
                        placeholder="Run",
                        visible_when=Condition(
                            "processor.modulestomp.use_export", "equals", True
                        ),
                        required_when=Condition(
                            "processor.modulestomp.use_export", "equals", True
                        ),
                    ),
                ),
            )
        )

    def configure(self, ctx: ConfigureContext) -> PluginPlan:
        if ctx.config.get("processor.modulestomp.use_export", bool):
            export_name = ctx.config.get("processor.modulestomp.export_name", str)
            if not export_name or not export_name.strip():
                raise VelesError(
                    "processor.modulestomp.export_name is required when use_export is enabled"
                )
        return PluginPlan()


PLUGIN = ModuleStompProcessorPlugin()
