from __future__ import annotations

from buildtools import ROOT
from buildtools.build import ResolvedBuild, prepare_build
from buildtools.commands.base import Command
from buildtools.console import colorize
from buildtools.plugins.api import HOOK_EVENTS, PipelinePluginPlan
from buildtools.tools import ToolInfo


def _report(text: object, color: str, enabled: bool) -> str:
    return colorize(text, color, enabled)


def _title(text: str, enabled: bool) -> None:
    print(_report(text, "blue", enabled))


def _normal(text: str, enabled: bool) -> None:
    print(_report(text, "white", enabled))


def _tool_color(info: ToolInfo) -> str:
    if info.ok:
        return "green"
    if info.path is None:
        return "red"
    if info.major is None:
        return "yellow"
    return "red"


def print_plan(build: ResolvedBuild, color: bool | None = None) -> None:
    use_color = build.color_output if color is None else color

    _title("Build plan (non-executing preview)", use_color)
    _normal(
        "  This command describes configuration only; it does not invoke a provider.",
        use_color,
    )
    _normal(f"  config      : {build.config_path}", use_color)
    _normal(f"  cache dir   : {build.build_dir}", use_color)
    _normal(f"  dist dir    : {build.dist_dir}", use_color)
    _normal(f"  compilation : {build.native_core.format}", use_color)
    _normal(f"  core output : {build.core.format}", use_color)
    _normal(f"  jobs        : {build.jobs}", use_color)
    passes = ", ".join(build.llvm_passes) if build.llvm_passes else "(none)"
    _normal(f"  llvm passes : {passes}", use_color)
    transforms = (
        " -> ".join(transform.name for transform in build.output_plan.transforms)
        or "(none)"
    )
    _normal(f"  active xforms: {transforms}", use_color)

    print()
    _title("Provider preview (non-executing)", use_color)
    if build.provider is None:
        _normal("  requested    : (not applicable)", use_color)
    else:
        manifest = build.provider.manifest
        _normal(f"  requested    : {build.provider.selector}", use_color)
        _normal(f"  identity     : {manifest.provider_id}", use_color)
        _normal(f"  name         : {manifest.name}", use_color)
        _normal(f"  manifest     : {manifest.origin}", use_color)
        _normal(f"  schema       : {manifest.schema_version}", use_color)
        _normal(f"  inputs       : {', '.join(manifest.input_formats)}", use_color)
        _normal(f"  tools        : {', '.join(manifest.tools)}", use_color)
        _normal("  assets       :", use_color)
        for reference in manifest.asset_references:
            _normal(f"    - {reference}", use_color)
        entry_point = manifest.expectations.entry_point or "(not documented)"
        _normal(f"  entry point  : {entry_point}", use_color)
        implementation = build.provider.implementation or "(metadata only)"
        _normal(f"  implementation: {implementation}", use_color)

    print()
    _title("Output-plugin packaging", use_color)
    _normal(f"  plugin       : {build.registry.output.plugin_id}", use_color)
    _normal(
        f"  accepts      : {', '.join(build.output_plan.accepted_core_formats)}",
        use_color,
    )
    if build.output_plan.summary:
        for key, value in build.output_plan.summary.items():
            _normal(f"  {key:<13}: {value}", use_color)
    else:
        _normal("  details      : (none)", use_color)

    print()
    _title("Plugins", use_color)
    for plugin in build.registry.plugins:
        _normal(f"  {plugin.plugin_id}", use_color)

    print()
    _title("Plugin relationships", use_color)
    for plugin in build.registry.plugins:
        for dependency in plugin.plan.requires:
            _normal(f"  {plugin.plugin_id} requires {dependency}", use_color)
    for event in HOOK_EVENTS:
        for plugin_id, hook in build.registry.hooks(event):
            _normal(
                f"  {event}: {plugin_id}.{hook.function} (order {hook.order})",
                use_color,
            )

    print()
    _title("Generators", use_color)
    generators = build.registry.generators()
    if not generators:
        _normal("  (none)", use_color)
    for plugin, generator in generators:
        _normal(f"  {plugin.plugin_id}:{generator.name}", use_color)
        for output in generator.outputs:
            _normal(f"    output: {output}", use_color)
        for tool in generator.required_tools:
            _normal(f"    tool: {tool}", use_color)

    print()
    _title("Instance value contributors", use_color)
    contributors = [
        plugin.plugin_id
        for plugin in build.registry.plugins
        if plugin.plan.instance_values is not None
        or isinstance(plugin.plan, PipelinePluginPlan)
    ]
    if not contributors:
        _normal("  (none)", use_color)
    for plugin_id in contributors:
        _normal(f"  {plugin_id}", use_color)

    print()
    _title("Resolved active-build tools", use_color)
    for name, info in build.tools.items():
        marker = "ok" if info.ok else "bad"
        state = _report(f"{marker:<3}", _tool_color(info), use_color)
        detail = _report(f"{name:<24} {info.path or info.version}", "white", use_color)
        print(f"  {state} {detail}")

    print()
    _title("Include directories", use_color)
    for include_dir in build.graph.include_dirs:
        _normal(f"  {include_dir}", use_color)

    print()
    _title("Libraries", use_color)
    for library in build.graph.libraries or ["(none)"]:
        _normal(f"  {library}", use_color)

    print()
    _title("Native backend", use_color)
    _normal(f"  makefile     : {build.native.makefile}", use_color)
    _normal(f"  artifact     : {build.native.artifact}", use_color)
    _normal(f"  C units      : {len(build.native.compile_units)}", use_color)
    _normal(f"  assembly     : {len(build.native.assembly_units)}", use_color)

    print()
    _title("C sources", use_color)
    for source in build.graph.sources:
        try:
            label = source.relative_to(ROOT)
        except ValueError:
            label = source
        _normal(f"  {label}", use_color)


def run(argv: list[str]) -> int:
    print_plan(prepare_build(argv, "veles.py plan", provider_preview=True))
    return 0


COMMAND = Command(
    "plan",
    "print the immutable build plan without running generators",
    run,
)
