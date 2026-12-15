import base64
from pathlib import Path

from buildtools import ROOT
from buildtools.core import ArtifactTransform
from buildtools.errors import VelesError
from buildtools.plugins import (
    ConfigField,
    ConfigSchema,
    FieldUI,
    OutputPlan,
    OutputPluginPlan,
    Plugin,
)

_DEFAULT_WRAPPER = Path(__file__).parent / "default" / "wrapper.ps1"


def transform_powershell(ctx, artifact: Path) -> Path:
    shellcode = artifact.read_bytes()
    encoded = base64.b64encode(shellcode).decode("ascii")
    wrapper = ctx.config.get("output.powershell.template", Path)
    if wrapper is not None and not wrapper.is_absolute():
        wrapper = ROOT / wrapper
    if wrapper is None:
        wrapper = _DEFAULT_WRAPPER
    if not wrapper.is_file():
        raise VelesError(f"PowerShell template does not exist: {wrapper}")
    destination = ctx.build_dir / "transforms" / "powershell" / f"{artifact.stem}.ps1"
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(wrapper.read_text().replace("{{SHELLCODE_B64}}", encoded))
    return destination


class PowerShellOutputPlugin(Plugin):
    def schema(self) -> ConfigSchema:
        return ConfigSchema(
            (
                ConfigField(
                    key="output.powershell.template",
                    value_type=Path,
                    description="Path to a PowerShell wrapper template",
                    default=None,
                    ui=FieldUI(
                        label="PowerShell template",
                        format="file-upload",
                        accept=".ps1",
                    ),
                ),
            )
        )

    def configure(self, ctx) -> OutputPluginPlan:
        return OutputPluginPlan(
            output=OutputPlan(
                accepted_core_formats=("shellcode",),
                transforms=(
                    ArtifactTransform("powershell-wrapper", transform_powershell),
                ),
                summary={"format": "PowerShell"},
            )
        )


PLUGIN = PowerShellOutputPlugin()
