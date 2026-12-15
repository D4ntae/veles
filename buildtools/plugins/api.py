from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from types import MappingProxyType
from typing import Callable, Mapping

from buildtools.core.api import ArtifactTransform, NativeCoreType
from buildtools.schema import CDefine, ConfigSchema, ResolvedConfig


@dataclass(frozen=True)
class ConfigureContext:
    config: ResolvedConfig
    build_dir: Path


@dataclass(frozen=True)
class GenerateContext:
    config: ResolvedConfig
    outputs: tuple[Path, ...]
    tools: Mapping[str, str]
    encode_pipeline: Callable[[bytes], bytes]
    verbosity: int


InstanceValuePacker = Callable[[ResolvedConfig], Mapping[str, bytes]]
PipelineEncoder = Callable[[bytes], bytes]


@dataclass(frozen=True)
class GeneratorPlan:
    name: str
    outputs: tuple[Path, ...]
    required_tools: tuple[str, ...]
    run: Callable[[GenerateContext], None]


@dataclass(frozen=True)
class PreparedPipelineStage:
    encode: PipelineEncoder
    instance_values: Mapping[str, bytes] = field(
        default_factory=lambda: MappingProxyType({})
    )


@dataclass(frozen=True)
class PipelineStagePlan:
    name: str
    decode_function: str
    prepare: Callable[[ResolvedConfig, bool], PreparedPipelineStage]


@dataclass(frozen=True)
class PublishedFile:
    source: Path
    destination: Path


@dataclass(frozen=True)
class OutputPlan:
    accepted_core_formats: tuple[str, ...]
    # Packaging may supply a specialized native entry contract. Core format
    # selection and shellcode conversion remain core-owned.
    core: NativeCoreType | None = None
    transforms: tuple[ArtifactTransform, ...] = ()
    artifact_name: str | None = None
    companion_files: tuple[PublishedFile, ...] = ()
    summary: Mapping[str, str] = field(default_factory=dict)


HOOK_EVENTS = (
    "after_initialize",
    "after_fetch",
    "after_decode",
    "after_process",
    "after_execute",
)


@dataclass(frozen=True)
class Hook:
    event: str
    function: str
    order: int = 0


@dataclass(frozen=True)
class PluginPlan:
    sources: tuple[Path, ...] = ()
    include_dirs: tuple[Path, ...] = ()
    libraries: tuple[str, ...] = ()
    defines: tuple[CDefine, ...] = ()
    instance_values: InstanceValuePacker | None = None
    generators: tuple[GeneratorPlan, ...] = ()
    link_inputs: tuple[Path, ...] = ()
    requires: tuple[str, ...] = ()
    hooks: tuple[Hook, ...] = ()


@dataclass(frozen=True, kw_only=True)
class PipelinePluginPlan(PluginPlan):
    pipeline_stage: PipelineStagePlan


@dataclass(frozen=True, kw_only=True)
class OutputPluginPlan(PluginPlan):
    output: OutputPlan


class Plugin:
    def schema(self) -> ConfigSchema:
        return ConfigSchema()

    def configure(self, ctx: ConfigureContext) -> PluginPlan:
        return PluginPlan()


PAYLOAD_TYPES = ("pe", "shellcode")


class ProcessorPlugin(Plugin):
    """Category contract for plugins that prepare decoded payloads."""

    supported_payload_types: tuple[str, ...] = ()
