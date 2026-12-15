from __future__ import annotations

import argparse
import glob
import os
import struct
from dataclasses import dataclass, replace
from pathlib import Path
from types import MappingProxyType
from typing import Mapping

from build_options import CORE_SCHEMA
from buildtools import CACHE_DIR, DIST_DIR, ROOT
from buildtools.codegen import (
    encrypt_and_write_instance_seed,
    write_generated_header,
    write_plugin_selection,
    write_runtime_hooks,
)
from buildtools.clean import (
    clean_build_directory,
    prepare_build_directory,
    resolve_build_dir,
    validate_build_directory,
)
from buildtools.config import load_toml, resolve_config, validate_bootstrap
from buildtools.core import (
    ArtifactTransform,
    Core,
    DllCore,
    ExeCore,
    NativeCoreType,
    ShellcodeCore,
    prepare_core,
)
from buildtools.errors import VelesError
from buildtools.graph import BuildGraph
from buildtools.native import NativeBuild, create_native_build
from buildtools.pipeline import generate_pipeline_header
from buildtools.plugins import PluginCatalog, PluginRegistry, PreparedArtifact
from buildtools.plugins.api import HOOK_EVENTS, OutputPlan
from buildtools.providers import (
    ProviderSelection,
    provider_transform,
    resolve_provider,
)
from buildtools.schema import ConfigSchema, ResolvedConfig
from buildtools.tools import ToolInfo, resolve_required_tools


@dataclass(frozen=True)
class ResolvedBuild:
    config: ResolvedConfig
    registry: PluginRegistry
    graph: BuildGraph
    output_plan: OutputPlan
    tools: Mapping[str, ToolInfo]
    llvm_passes: tuple[str, ...]
    native: NativeBuild
    config_path: Path
    verbosity: int
    jobs: int
    dist_dir: Path
    color_output: bool
    build_dir: Path
    core: Core
    native_core: NativeCoreType
    provider: ProviderSelection | None = None

    @property
    def generated_include_dir(self) -> Path:
        return self.build_dir / "generated" / "include"

    @property
    def core_artifact(self) -> Path:
        return self.native.artifact


def _config_path(argv: list[str]) -> Path:
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--config", type=Path, default=ROOT / "build.toml")
    args, _ = parser.parse_known_args(argv)
    path = args.config.expanduser()
    try:
        return (path if path.is_absolute() else ROOT / path).resolve()
    except OSError as exc:
        raise VelesError(f"could not resolve configuration path {path}: {exc}") from exc


def _build_parser(
    schema: ConfigSchema,
    prog: str,
    allow_clean: bool,
) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=prog,
        description="Build using one validated core and plugin configuration schema.",
    )
    parser.add_argument("--config", type=Path, default=ROOT / "build.toml")
    for field in schema.fields:
        if not field.cli_flag:
            continue
        flag = f"--{field.cli_flag}"
        if field.value_type is bool:
            parser.add_argument(
                flag,
                dest=field.key,
                action=argparse.BooleanOptionalAction,
                default=None,
                help=field.description,
            )
            continue
        kwargs: dict = {"dest": field.key, "default": None, "help": field.description}
        if field.value_type is int:
            kwargs["type"] = int
            kwargs["metavar"] = "INT"
        elif field.value_type is Path:
            kwargs["type"] = Path
            kwargs["metavar"] = "PATH"
        elif field.value_type is str and field.choices is None:
            kwargs["metavar"] = "VALUE"
        elif field.value_type is tuple:
            kwargs["metavar"] = "VALUE[,VALUE,...]"
        if field.choices is not None:
            kwargs["choices"] = list(field.choices)
        parser.add_argument(flag, **kwargs)
    parser.add_argument(
        "--dist-dir",
        type=Path,
        metavar="PATH",
        default=DIST_DIR,
        help="final artifact directory (default: dist/)",
    )
    parser.add_argument(
        "--cache-dir",
        "--build-dir",
        dest="build_dir",
        type=Path,
        metavar="PATH",
        default=CACHE_DIR,
        help="isolated build cache directory (default: cache/)",
    )
    parser.add_argument(
        "--jobs",
        type=int,
        metavar="N",
        default=max(1, os.cpu_count() or 1),
        help="parallel native build jobs (default: available CPUs)",
    )
    parser.add_argument(
        "--no-color",
        action="store_true",
        help="disable colored command output",
    )
    if allow_clean:
        parser.add_argument(
            "--clean",
            action="store_true",
            help="remove the build cache first; replace distribution only on success",
        )
    parser.add_argument("-v", dest="verbose", action="count", default=0)
    return parser


def _parse_cli(
    schema: ConfigSchema,
    argv: list[str],
    prog: str,
    allow_clean: bool,
):
    parser = _build_parser(schema, prog, allow_clean)
    args = parser.parse_args(argv)
    overrides: dict[str, object] = {}
    for field in schema.fields:
        value = getattr(args, field.key, None)
        if value is not None and field.value_type is tuple:
            value = [item.strip() for item in str(value).split(",") if item.strip()]
        overrides[field.key] = value
    dist_dir = args.dist_dir
    if not dist_dir.is_absolute():
        dist_dir = ROOT / dist_dir
    build_dir = args.build_dir
    if not build_dir.is_absolute():
        build_dir = ROOT / build_dir
    if args.jobs < 1:
        parser.error("--jobs must be at least 1")
    try:
        resolved_dist = resolve_build_dir(dist_dir)
        resolved_build = resolve_build_dir(build_dir)
    except (OSError, ValueError) as exc:
        raise VelesError(str(exc)) from exc
    if resolved_dist.is_relative_to(resolved_build) or resolved_build.is_relative_to(
        resolved_dist
    ):
        raise VelesError("--cache-dir and --dist-dir must not overlap")
    return (
        overrides,
        args.verbose,
        args.jobs,
        resolved_dist,
        not args.no_color,
        resolved_build,
        bool(getattr(args, "clean", False)),
    )


def _validate_active_defines(
    config: ResolvedConfig,
    registry: PluginRegistry,
) -> None:
    owners = {
        definition.name: "resolved configuration" for definition in config.c_defines()
    }
    if len(owners) != len(config.c_defines()):
        raise VelesError("resolved configuration emits a duplicate C definition")
    definitions = (*owners.items(), *registry.definition_owners())
    for name, owner in definitions:
        if name.startswith("VELES_PLUGIN_"):
            raise VelesError(
                f"C define {name!r} from {owner} uses the reserved "
                "plugin-selection prefix"
            )
    for name, owner in registry.definition_owners():
        previous = owners.get(name)
        if previous is not None:
            raise VelesError(
                f"active C define {name!r} is emitted by both {previous} and {owner}"
            )
        owners[name] = owner


def _resolve_passes(config: ResolvedConfig) -> tuple[str, ...]:
    raw = config.get("build.llvm_passes", tuple, ())
    if not all(isinstance(value, str) for value in raw):
        raise VelesError("build.llvm_passes must be an array of strings")
    available = {
        os.path.splitext(os.path.basename(path))[0]
        for path in glob.glob(str(ROOT / "llvm-passes" / "*.so"))
    }
    for name in raw:
        if name not in available:
            choices = ", ".join(sorted(available)) or "(none)"
            raise VelesError(f"LLVM pass {name!r} is unavailable; installed: {choices}")
    return tuple(raw)


def _core_sources() -> list[Path]:
    sources: list[Path] = []
    for pattern in ("src/lib/**/*.c", "src/core/**/*.c"):
        sources.extend(sorted(ROOT.glob(pattern)))
    sources.extend(sorted(ROOT.glob("src/*.c")))
    return sources


def _default_native_core(
    core_format: str,
    config: ResolvedConfig,
    config_path: Path,
    *,
    shellcode_intermediate: bool = False,
) -> NativeCoreType:
    entries = ROOT / "src" / "core_entries"
    if core_format == "exe":
        return ExeCore(entry_source=entries / "exe.c")
    if core_format != "dll":
        raise VelesError(f"unsupported native core format: {core_format!r}")
    source = config.get("build.dll.source", Path)
    if shellcode_intermediate:
        source = entries / "shellcode.c"
    elif source is None:
        source = entries / "dll.c"
    elif not source.is_absolute():
        source = config_path.parent / source
    return DllCore(entry_source=source)


def _resolve_core_and_output(
    config: ResolvedConfig,
    config_path: Path,
    output: OutputPlan,
    *,
    output_plugin_id: str,
    provider_preview: bool,
) -> tuple[Core, NativeCoreType, ProviderSelection | None, OutputPlan]:
    core_format = config.require("payload.format", str)
    if core_format not in output.accepted_core_formats:
        accepted = ", ".join(output.accepted_core_formats)
        raise VelesError(
            f"output plugin {output_plugin_id} cannot package core format "
            f"{core_format!r}; "
            f"accepted formats: {accepted}"
        )
    provider: ProviderSelection | None = None
    provider_transforms: tuple[ArtifactTransform, ...] = ()

    if core_format == "shellcode":
        if output.core is not None:
            raise VelesError(
                "shellcode packaging plugins cannot replace the provider's "
                "native intermediate"
            )
        if config.get("build.dll.source", Path) is not None:
            raise VelesError(
                "build.dll.source is only valid for payload.format = 'dll'"
            )
        provider = resolve_provider(
            config,
            config_path,
            input_format=None,
            require_implementation=not provider_preview,
        )
        if "pe-dll" in provider.manifest.input_formats:
            native_core = _default_native_core(
                "dll", config, config_path, shellcode_intermediate=True
            )
        elif "pe-exe" in provider.manifest.input_formats:
            native_core = _default_native_core("exe", config, config_path)
        else:
            raise VelesError(
                f"shellcode provider {provider.manifest.provider_id!r} has no "
                "supported PE intermediate format"
            )
        requested_core: Core = ShellcodeCore(
            provider_id=provider.manifest.provider_id,
            intermediate=native_core,
        )
        provider_transforms = (provider_transform(provider),)
    else:
        provider_was_selected = config.sources.get("build.shellcode.provider") in {
            "toml",
            "cli",
        }
        if (
            config.get("build.shellcode.definition", Path) is not None
            or provider_was_selected
        ):
            raise VelesError(
                "build.shellcode settings are only valid for "
                "payload.format = 'shellcode'"
            )
        if core_format != "dll" and config.get("build.dll.source", Path) is not None:
            raise VelesError(
                "build.dll.source is only valid for payload.format = 'dll'"
            )
        if output.core is not None and config.get("build.dll.source", Path) is not None:
            raise VelesError(
                "build.dll.source conflicts with the selected output plugin's "
                "DLL entry contract"
            )
        native_core = output.core or _default_native_core(
            core_format, config, config_path
        )
        if native_core.format != core_format:
            raise VelesError(
                f"output plugin customizes a {native_core.format!r} core but "
                f"payload.format is {core_format!r}"
            )
        requested_core = native_core

    subsystem = config.require("build.subsystem", str)
    if native_core.format != "exe" and subsystem != "windows":
        raise VelesError("build.subsystem = 'console' requires an EXE native core")

    transforms = (
        *provider_transforms,
        *output.transforms,
    )
    resolved: list[ArtifactTransform] = []
    for transform in transforms:
        conflict = next(
            (
                previous
                for previous in resolved
                if previous.name in transform.conflicts_with
                or transform.name in previous.conflicts_with
            ),
            None,
        )
        if conflict is not None:
            raise VelesError(
                f"output transforms {conflict.name} and {transform.name} "
                "cannot be combined"
            )
        resolved.append(transform)
    return (
        requested_core,
        native_core,
        provider,
        replace(output, core=native_core, transforms=tuple(resolved)),
    )


def _compose_graph(registry: PluginRegistry, core: NativeCoreType) -> BuildGraph:
    core_sources = _core_sources()
    plugin_sources = [
        (plugin.plugin_id, plugin.path, source.resolve())
        for plugin in registry.plugins
        for source in plugin.plan.sources
    ]
    owner = registry.output
    plugin_sources.extend(
        (owner.plugin_id, owner.path, source.resolve())
        for source in (core.entry_source, *core.additional_sources)
    )
    all_sources = [*core_sources, *(source for _, _, source in plugin_sources)]
    include_dirs = tuple(
        dict.fromkeys(
            include.resolve()
            for plugin in registry.plugins
            for include in plugin.plan.include_dirs
        )
    )
    libraries = tuple(dict.fromkeys((*registry.libraries(), *core.libraries)))
    return BuildGraph(
        sources=tuple(dict.fromkeys(source.resolve() for source in all_sources)),
        plugin_sources=tuple(dict.fromkeys(plugin_sources)),
        include_dirs=include_dirs,
        libraries=libraries,
    )


def prepare_build(
    argv: list[str],
    prog: str,
    *,
    allow_clean: bool = False,
    force_clean: bool = False,
    provider_preview: bool = False,
) -> ResolvedBuild:
    if "--help" in argv or "-h" in argv:
        help_schema = CORE_SCHEMA
        help_note = "Pass --config PATH --help to include selected plugin options."
        if any(arg == "--config" or arg.startswith("--config=") for arg in argv):
            try:
                help_config = load_toml(_config_path(argv))
                validate_bootstrap(help_config)
                help_registry = PluginRegistry.select(
                    help_config, PluginCatalog.discover()
                )
                help_schema = help_registry.combined_schema(CORE_SCHEMA)
            except VelesError as exc:
                help_note = f"Plugin-specific help unavailable: {exc}"
        parser = _build_parser(help_schema, prog, allow_clean)
        parser.epilog = help_note
        parser.print_help()
        raise SystemExit(0)
    config_path = _config_path(argv)
    toml_cfg = load_toml(config_path)
    validate_bootstrap(toml_cfg)
    catalog = PluginCatalog.discover()
    registry = PluginRegistry.select(toml_cfg, catalog)
    schema = registry.combined_schema(CORE_SCHEMA)
    (
        overrides,
        verbosity,
        jobs,
        dist_dir,
        color_output,
        build_dir,
        requested_clean,
    ) = _parse_cli(schema, argv, prog, allow_clean)
    config = resolve_config(toml_cfg, schema, overrides)
    registry.configure(config, build_dir)
    _validate_active_defines(config, registry)
    core, native_core, provider, output = _resolve_core_and_output(
        config,
        config_path,
        registry.output_plan(),
        output_plugin_id=registry.output.plugin_id,
        provider_preview=provider_preview,
    )
    passes = _resolve_passes(config)
    extra_tools = [
        *registry.required_tools(),
        *(tool for transform in output.transforms for tool in transform.required_tools),
    ]
    resolved_tools = resolve_required_tools(list(passes), extra_tools)
    tools = MappingProxyType(dict(resolved_tools))

    try:
        for path in (build_dir, dist_dir):
            validate_build_directory(path)
        if requested_clean or force_clean:
            # Keep the previous distribution until staged publication succeeds.
            clean_build_directory(build_dir)
        # Core preparation can write generated metadata; claim the validated
        # cache directory before any such writes occur.
        prepare_build_directory(build_dir)
    except (OSError, ValueError) as exc:
        raise VelesError(f"invalid build output directory: {exc}") from exc

    prepared_native = prepare_core(native_core, build_dir)
    if isinstance(core, ShellcodeCore):
        core = replace(core, intermediate=prepared_native)
    else:
        core = prepared_native
    output = replace(output, core=prepared_native)
    graph = _compose_graph(registry, prepared_native)
    link_inputs = registry.link_inputs()
    native = create_native_build(
        graph,
        config,
        prepared_native,
        build_dir,
        tools,
        passes,
        link_inputs,
    )
    return ResolvedBuild(
        config=config,
        registry=registry,
        graph=graph,
        output_plan=output,
        tools=tools,
        llvm_passes=passes,
        native=native,
        config_path=config_path,
        verbosity=verbosity,
        jobs=jobs,
        dist_dir=dist_dir,
        color_output=color_output,
        build_dir=build_dir,
        core=core,
        native_core=prepared_native,
        provider=provider,
    )


def write_config_headers(build: ResolvedBuild, artifact: PreparedArtifact) -> None:
    config = build.config
    generated = build.generated_include_dir
    defines = tuple((*config.c_defines(), *artifact.defines))
    write_generated_header(
        defines,
        build.verbosity,
        generated / "config_generated.h",
    )


def write_encrypted_instance(build: ResolvedBuild, artifact: PreparedArtifact) -> None:
    key = os.urandom(16)
    values = dict(build.registry.pack_instance_values(build.config, artifact))
    for name, value in (
        (
            "build.mode",
            struct.pack("8s", build.config.require("build.mode", str).encode("ascii")),
        ),
        (
            "build.payload_type",
            struct.pack(
                "16s", build.config.require("build.payload_type", str).encode("ascii")
            ),
        ),
    ):
        if name in values:
            raise VelesError(
                f"instance key {name!r} is reserved for core build settings"
            )
        values[name] = value
    encrypt_and_write_instance_seed(
        values,
        key,
        build.verbosity,
        build.generated_include_dir / "instance_seed.h",
    )


def write_generated_build_metadata(build: ResolvedBuild) -> None:
    generated = build.generated_include_dir
    write_plugin_selection(
        build.registry.plugin_selections(),
        build.verbosity,
        generated / "plugin_selection.h",
    )
    write_runtime_hooks(
        {event: build.registry.hooks(event) for event in HOOK_EVENTS},
        build.verbosity,
        generated / "runtime_hooks.h",
    )
    generate_pipeline_header(
        build.registry.pipeline_plugins(),
        generated / "pipeline_stages.h",
        build.verbosity,
    )
