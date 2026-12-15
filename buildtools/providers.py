from __future__ import annotations

import importlib.util
import re
import sys
import tomllib
from dataclasses import dataclass
from pathlib import Path

from buildtools import ROOT
from buildtools.core.api import ArtifactTransform, TransformContext
from buildtools.errors import VelesError
from buildtools.schema import ResolvedConfig


SUPPORTED_SCHEMA_VERSIONS = {1}
SUPPORTED_INPUT_FORMATS = {"pe-exe", "pe-dll", "raw"}
BUILTIN_PROVIDER_MANIFESTS = {
    "crystal-palace": ROOT / "providers" / "crystal_palace" / "provider.toml",
}
_IDENTIFIER = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
_TOOL_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.+-]*$")


@dataclass(frozen=True)
class ProviderExpectations:
    entry_point: str | None = None


@dataclass(frozen=True)
class ProviderManifest:
    schema_version: int
    provider_id: str
    name: str
    input_formats: tuple[str, ...]
    tools: tuple[str, ...]
    assets: tuple[Path, ...]
    asset_references: tuple[str, ...]
    expectations: ProviderExpectations
    origin: Path


@dataclass(frozen=True)
class ProviderSelection:
    selector: str
    manifest: ProviderManifest
    implementation: Path | None


class ShellcodeProvider:
    provider_id: str = ""

    def convert(self, ctx: TransformContext, artifact: Path) -> Path:
        raise NotImplementedError


def _error(path: Path, setting: str, message: str) -> VelesError:
    return VelesError(f"provider manifest {path}: {setting}: {message}")


def _string(
    value: object, path: Path, setting: str, *, optional: bool = False
) -> str | None:
    if value is None and optional:
        return None
    if not isinstance(value, str) or not value.strip():
        raise _error(path, setting, "must be a non-empty string")
    return value


def _string_array(
    value: object, path: Path, setting: str, *, allow_empty: bool = False
) -> tuple[str, ...]:
    if not isinstance(value, list) or (not value and not allow_empty):
        qualifier = "an array" if allow_empty else "a non-empty array"
        raise _error(path, setting, f"must be {qualifier} of strings")
    if not all(isinstance(item, str) and item for item in value):
        raise _error(path, setting, "must contain only non-empty strings")
    result = tuple(value)
    if len(result) != len(set(result)):
        raise _error(path, setting, "must not contain duplicate values")
    return result


def load_provider_manifest(path: Path) -> ProviderManifest:
    try:
        origin = path.expanduser().resolve(strict=True)
    except (OSError, RuntimeError) as exc:
        raise VelesError(f"provider manifest not found: {path}") from exc
    if not origin.is_file():
        raise VelesError(f"provider manifest is not a file: {origin}")
    try:
        with origin.open("rb") as manifest_file:
            data = tomllib.load(manifest_file)
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise VelesError(f"failed to read provider manifest {origin}: {exc}") from exc

    unknown_sections = sorted(
        set(data) - {"schema_version", "provider", "expectations"}
    )
    if unknown_sections:
        raise _error(origin, "root", f"unknown field(s): {', '.join(unknown_sections)}")

    version = data.get("schema_version")
    if type(version) is not int:
        raise _error(origin, "schema_version", "must be an integer")
    if version not in SUPPORTED_SCHEMA_VERSIONS:
        supported = ", ".join(str(item) for item in sorted(SUPPORTED_SCHEMA_VERSIONS))
        raise _error(
            origin,
            "schema_version",
            f"unsupported version {version}; supported: {supported}",
        )

    provider = data.get("provider")
    if not isinstance(provider, dict):
        raise _error(origin, "provider", "[provider] is required")
    allowed_provider = {
        "id",
        "name",
        "input_formats",
        "tools",
        "assets",
    }
    unknown = sorted(set(provider) - allowed_provider)
    if unknown:
        raise _error(origin, "provider", f"unknown field(s): {', '.join(unknown)}")

    provider_id = _string(provider.get("id"), origin, "provider.id")
    assert provider_id is not None
    if not _IDENTIFIER.fullmatch(provider_id):
        raise _error(
            origin,
            "provider.id",
            "must use lowercase letters, digits, and single hyphens",
        )
    name = _string(provider.get("name"), origin, "provider.name")
    assert name is not None
    input_formats = _string_array(
        provider.get("input_formats"), origin, "provider.input_formats"
    )
    unknown_formats = sorted(set(input_formats) - SUPPORTED_INPUT_FORMATS)
    if unknown_formats:
        raise _error(
            origin,
            "provider.input_formats",
            f"unknown value(s): {', '.join(unknown_formats)}",
        )
    tools = _string_array(
        provider.get("tools"), origin, "provider.tools", allow_empty=True
    )
    invalid_tool = next(
        (tool for tool in tools if not _TOOL_NAME.fullmatch(tool)), None
    )
    if invalid_tool is not None:
        raise _error(origin, "provider.tools", f"invalid tool name {invalid_tool!r}")

    references = _string_array(
        provider.get("assets"), origin, "provider.assets", allow_empty=True
    )
    assets: list[Path] = []
    for reference in references:
        relative = Path(reference)
        if relative.is_absolute() or reference in {".", ".."} or ".." in relative.parts:
            raise _error(
                origin, "provider.assets", f"invalid relative path {reference!r}"
            )
        try:
            asset = (origin.parent / relative).resolve(strict=True)
        except (OSError, RuntimeError) as exc:
            raise _error(
                origin, "provider.assets", f"asset not found: {reference}"
            ) from exc
        if not asset.is_relative_to(origin.parent):
            raise _error(
                origin,
                "provider.assets",
                f"asset resolves outside the provider directory: {reference}",
            )
        if not asset.is_file():
            raise _error(origin, "provider.assets", f"asset is not a file: {reference}")
        assets.append(asset)

    raw_expectations = data.get("expectations", {})
    if not isinstance(raw_expectations, dict):
        raise _error(origin, "expectations", "must be a table")
    unknown = sorted(set(raw_expectations) - {"entry_point"})
    if unknown:
        raise _error(origin, "expectations", f"unknown field(s): {', '.join(unknown)}")
    expectations = ProviderExpectations(
        _string(
            raw_expectations.get("entry_point"),
            origin,
            "expectations.entry_point",
            optional=True,
        )
    )
    return ProviderManifest(
        version,
        provider_id,
        name,
        input_formats,
        tools,
        tuple(assets),
        references,
        expectations,
        origin,
    )


def resolve_provider(
    config: ResolvedConfig,
    config_path: Path,
    *,
    input_format: str | None,
    require_implementation: bool,
) -> ProviderSelection:
    selector = config.get("build.shellcode.provider", str, "crystal-palace")
    definition = config.get("build.shellcode.definition", Path)
    if selector == "custom":
        if definition is None:
            raise VelesError(
                "build.shellcode.definition is required when provider is 'custom'"
            )
        manifest_path = (
            definition if definition.is_absolute() else config_path.parent / definition
        )
    else:
        if definition is not None:
            raise VelesError(
                "build.shellcode.definition is only valid when provider is 'custom'"
            )
        try:
            manifest_path = BUILTIN_PROVIDER_MANIFESTS[selector]
        except KeyError as exc:
            choices = ", ".join((*sorted(BUILTIN_PROVIDER_MANIFESTS), "custom"))
            raise VelesError(
                f"build.shellcode.provider must be one of: {choices}"
            ) from exc

    try:
        manifest = load_provider_manifest(manifest_path)
    except VelesError as exc:
        setting = (
            "build.shellcode.definition"
            if selector == "custom"
            else f"built-in provider {selector!r}"
        )
        raise VelesError(f"{setting}: {exc}", exc.exit_code) from exc
    if selector == "custom":
        if (
            manifest.provider_id in BUILTIN_PROVIDER_MANIFESTS
            or manifest.provider_id == "custom"
        ):
            raise VelesError(
                f"provider manifest {manifest.origin}: provider.id must be a "
                "distinct non-built-in identity for a custom provider"
            )
    elif manifest.provider_id != selector:
        raise VelesError(
            f"provider manifest {manifest.origin}: provider.id "
            f"{manifest.provider_id!r} does not match requested provider "
            f"{selector!r}"
        )
    if input_format is not None and input_format not in manifest.input_formats:
        raise VelesError(
            f"provider {manifest.provider_id!r} does not accept intermediate "
            f"format {input_format!r}; "
            f"declared: {', '.join(manifest.input_formats)}"
        )
    implementation = manifest.origin.parent / "provider.py"
    declared_implementation = "provider.py" in manifest.asset_references
    if not declared_implementation or not implementation.is_file():
        implementation = None
    if require_implementation and implementation is None:
        detail = (
            "provider.assets must include 'provider.py'"
            if not declared_implementation
            else f"expected {manifest.origin.parent / 'provider.py'}"
        )
        raise VelesError(
            f"shellcode provider {manifest.provider_id!r} has no implementation; "
            f"{detail}"
        )
    return ProviderSelection(selector, manifest, implementation)


def _load_provider(selection: ProviderSelection) -> ShellcodeProvider:
    path = selection.implementation
    if path is None:
        raise VelesError(
            f"shellcode provider {selection.manifest.provider_id!r} "
            "has no implementation"
        )
    identity = selection.manifest.provider_id.replace("-", "_")
    module_name = f"veles_provider_{identity}_{abs(hash(path.resolve()))}"
    spec = importlib.util.spec_from_file_location(module_name, path)
    if spec is None or spec.loader is None:
        raise VelesError(f"could not load shellcode provider implementation: {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    try:
        spec.loader.exec_module(module)
    except Exception as exc:
        sys.modules.pop(module_name, None)
        raise VelesError(
            f"shellcode provider {selection.manifest.provider_id!r} "
            f"implementation import failed: {exc}"
        ) from exc
    provider = getattr(module, "PROVIDER", None)
    if not isinstance(provider, ShellcodeProvider):
        raise VelesError(
            f"shellcode provider implementation {path} must define PROVIDER "
            "as a ShellcodeProvider instance"
        )
    if provider.provider_id != selection.manifest.provider_id:
        raise VelesError(
            f"shellcode provider implementation {path} identifies as "
            f"{provider.provider_id!r}; expected {selection.manifest.provider_id!r}"
        )
    return provider


def provider_transform(selection: ProviderSelection) -> ArtifactTransform:
    def convert(ctx: TransformContext, artifact: Path) -> Path:
        provider = _load_provider(selection)
        try:
            result = provider.convert(ctx, artifact)
        except VelesError:
            raise
        except Exception as exc:
            raise VelesError(
                f"shellcode provider {selection.manifest.provider_id!r} failed: {exc}"
            ) from exc
        if not isinstance(result, Path):
            raise VelesError(
                f"shellcode provider {selection.manifest.provider_id!r} "
                "did not return a Path"
            )
        return result

    return ArtifactTransform(
        f"shellcode-provider:{selection.manifest.provider_id}",
        convert,
        selection.manifest.tools,
    )
