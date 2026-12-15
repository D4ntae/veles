from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Callable, ClassVar, Mapping

from buildtools.schema import ResolvedConfig


@dataclass(frozen=True)
class DllReferenceExportContract:
    reference: Path


@dataclass(frozen=True)
class DllNamedExportContract:
    names: tuple[str, ...]


DllExportContract = DllReferenceExportContract | DllNamedExportContract


@dataclass(frozen=True)
class DllExportTrigger:
    export_name: str
    source: Path
    local_symbol: str


@dataclass(frozen=True)
class DllMainTrigger:
    source: Path


DllTrigger = DllExportTrigger | DllMainTrigger


@dataclass(frozen=True)
class DllSideload:
    contract: DllExportContract | None
    original_module: str | None
    trigger: DllTrigger
    forward_unhandled_exports: bool = True


@dataclass(frozen=True, kw_only=True)
class NativeCore:
    entry_source: Path
    filename: str
    entry_symbol: str
    additional_sources: tuple[Path, ...] = ()
    link_inputs: tuple[Path, ...] = ()
    libraries: tuple[str, ...] = ()
    linker_options: tuple[str, ...] = ()


@dataclass(frozen=True, kw_only=True)
class ExeCore(NativeCore):
    format: ClassVar[str] = "exe"
    filename: str = "veles.exe"
    entry_symbol: str = "main"


@dataclass(frozen=True, kw_only=True)
class DllCore(NativeCore):
    format: ClassVar[str] = "dll"
    filename: str = "veles.dll"
    entry_symbol: str = "DllMain"
    sideload: DllSideload | None = None


NativeCoreType = ExeCore | DllCore


@dataclass(frozen=True, kw_only=True)
class ShellcodeCore:
    provider_id: str
    intermediate: NativeCoreType
    filename: str = "veles.bin"
    format: ClassVar[str] = "shellcode"


Core = NativeCoreType | ShellcodeCore


@dataclass(frozen=True)
class TransformContext:
    config: ResolvedConfig
    build_dir: Path
    tools: Mapping[str, str]
    verbosity: int


TransformFunction = Callable[[TransformContext, Path], Path]


@dataclass(frozen=True)
class ArtifactTransform:
    name: str
    run: TransformFunction
    required_tools: tuple[str, ...] = ()
    conflicts_with: frozenset[str] = frozenset()
