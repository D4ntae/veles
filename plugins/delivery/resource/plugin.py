import os
import struct
import subprocess
import sys
from pathlib import Path

from buildtools import ROOT
from buildtools.console import BOLD, RESET
from buildtools.errors import VelesError
from buildtools.plugins import (
    Condition,
    ConfigConstraint,
    ConfigField,
    ConfigSchema,
    ConfigureContext,
    FieldUI,
    GeneratorPlan,
    Plugin,
    PluginPlan,
)


def instance_values(config) -> dict[str, bytes]:
    return {
        "delivery.resource_id": struct.pack(
            "<I", config.get("delivery.resource.id", int)
        )
    }


def generate_resource(ctx) -> None:
    payload_path = ctx.config.get("payload.path", Path)
    if payload_path is None:
        raise VelesError("payload.path is required by delivery.resource")
    if not payload_path.is_absolute():
        payload_path = ROOT / payload_path
    if not payload_path.is_file():
        raise VelesError(f"payload does not exist: {payload_path}")

    original = payload_path.read_bytes()
    encoded = ctx.encode_pipeline(original)
    payload_bin, resource_source, resource_output = ctx.outputs
    payload_bin.parent.mkdir(parents=True, exist_ok=True)
    payload_bin.write_bytes(encoded)
    relative_payload = os.path.relpath(payload_bin, payload_bin.parent).replace(
        "\\", "/"
    )
    resource_id = ctx.config.get("delivery.resource.id", int)
    resource_source.write_text(f'{resource_id} RCDATA "{relative_payload}"\n')

    tool = ctx.tools["llvm-rc"]
    command = [tool, "/FO", str(resource_output), str(resource_source)]
    if ctx.verbosity >= 2:
        print(f"{BOLD}resource:{RESET} {' '.join(command)}")
    result = subprocess.run(command, cwd=ROOT, capture_output=True, text=True)
    if result.returncode != 0:
        if result.stdout:
            print(result.stdout, end="")
        if result.stderr:
            print(result.stderr, end="", file=sys.stderr)
        raise VelesError(
            f"llvm-rc failed with status {result.returncode}", result.returncode
        )
    if ctx.verbosity >= 1:
        print(f"encoded payload: {len(original)} -> {len(encoded)} bytes")
        try:
            label = resource_output.relative_to(ROOT)
        except ValueError:
            label = resource_output
        print(f"compiled resource: {label}")


class ResourceDeliveryPlugin(Plugin):
    def schema(self) -> ConfigSchema:
        return ConfigSchema(
            (
                ConfigField(
                    key="payload.path",
                    value_type=Path,
                    description="Payload binary to embed",
                    cli_flag="payload-path",
                    ui=FieldUI(
                        label="Payload file",
                        format="payload-upload",
                        file_options_endpoint="/api/v1/payloads",
                    ),
                ),
                ConfigField(
                    key="delivery.resource.id",
                    value_type=int,
                    description="PE resource identifier",
                    default=101,
                    minimum=1,
                    maximum=65535,
                    ui=FieldUI(label="Resource identifier"),
                ),
            ),
            constraints=(
                ConfigConstraint(
                    kind="any-of",
                    paths=("payload.path",),
                    message="Choose the payload to embed.",
                    error_path="payload",
                    when=Condition("plugins.delivery", "equals", "resource"),
                ),
            ),
        )

    def configure(self, ctx: ConfigureContext) -> PluginPlan:
        build = ctx.build_dir
        generator = GeneratorPlan(
            name="resource-payload",
            outputs=(
                build / "payload.bin",
                build / "payload.rc",
                build / "payload.res",
            ),
            required_tools=("llvm-rc",),
            run=generate_resource,
        )
        return PluginPlan(
            instance_values=instance_values,
            generators=(generator,),
            link_inputs=(build / "payload.res",),
        )


PLUGIN = ResourceDeliveryPlugin()
