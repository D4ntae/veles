from __future__ import annotations

import importlib
from dataclasses import dataclass, replace
from pathlib import Path
from types import MappingProxyType
from typing import Mapping

from buildtools import CACHE_DIR
from buildtools.errors import VelesError
from buildtools.plugins.api import (
    ConfigureContext,
    GenerateContext,
    GeneratorPlan,
    Hook,
    HOOK_EVENTS,
    OutputPlan,
    OutputPluginPlan,
    PAYLOAD_TYPES,
    PipelinePluginPlan,
    PipelineStagePlan,
    Plugin,
    PluginPlan,
    PreparedPipelineStage,
    ProcessorPlugin,
    PublishedFile,
)
from buildtools.plugins.catalog import (
    PLUGIN_CATEGORIES,
    CatalogPlugin,
    PluginCatalog,
)
from buildtools.schema import CDefine, ConfigSchema, ResolvedConfig


def _plugin_id(value: str, label: str) -> None:
    if not isinstance(value, str) or value.count(".") != 1:
        raise VelesError(f"{label} is not a plugin ID: {value!r}")
    category, name = value.split(".")
    if category not in PLUGIN_CATEGORIES:
        raise VelesError(f"{label} has an unknown category: {value!r}")
    _identifier(name, label)


@dataclass(frozen=True)
class SelectedPlugin:
    package: CatalogPlugin
    plugin: Plugin
    schema: ConfigSchema

    @property
    def plugin_id(self) -> str:
        return self.package.plugin_id

    @property
    def name(self) -> str:
        return self.package.name

    @property
    def category(self) -> str:
        return self.package.category

    @property
    def path(self) -> Path:
        return self.package.path


@dataclass(frozen=True)
class ResolvedPlugin(SelectedPlugin):
    plan: PluginPlan


@dataclass(frozen=True)
class PreparedArtifact:
    defines: tuple[CDefine, ...]
    pipeline_stages: Mapping[str, PreparedPipelineStage]
    pipeline_order: tuple[str, ...]

    def encode_pipeline(self, data: bytes) -> bytes:
        for name in self.pipeline_order:
            try:
                data = self.pipeline_stages[name].encode(data)
            except VelesError as exc:
                raise VelesError(
                    f"plugin pipeline.{name} encoder failed: {exc}", exc.exit_code
                ) from exc
            if not isinstance(data, bytes):
                raise VelesError(f"plugin pipeline.{name} encoder did not return bytes")
        return data


def load_builtin_plugin(package: CatalogPlugin) -> Plugin:
    module_path = package.path / "plugin.py"
    if module_path.is_file():
        module_name = (
            f"plugins.{package.category}.{package.plugin_id.split('.', 1)[1]}.plugin"
        )
        module = importlib.import_module(module_name)
        plugin = getattr(module, "PLUGIN", None)
        if not isinstance(plugin, Plugin):
            raise VelesError(
                f"plugin module {module_path} must define PLUGIN as a Plugin instance"
            )
    else:
        plugin = Plugin()
    if package.category == "processor":
        if not isinstance(plugin, ProcessorPlugin):
            raise VelesError(
                f"processor plugin {package.plugin_id} must define PLUGIN as a "
                "ProcessorPlugin instance"
            )
        supported = plugin.supported_payload_types
        if not isinstance(supported, tuple) or not supported:
            raise VelesError(
                f"processor plugin {package.plugin_id} must declare a nonempty "
                "supported_payload_types tuple"
            )
        if not all(isinstance(value, str) and value for value in supported):
            raise VelesError(
                f"processor plugin {package.plugin_id} supported_payload_types "
                "must contain nonempty strings"
            )
        if len(supported) != len(set(supported)):
            raise VelesError(
                f"processor plugin {package.plugin_id} declares duplicate payload types"
            )
        unknown = sorted(set(supported) - set(PAYLOAD_TYPES))
        if unknown:
            raise VelesError(
                f"processor plugin {package.plugin_id} declares unknown payload "
                f"types: {', '.join(unknown)}"
            )
    elif isinstance(plugin, ProcessorPlugin):
        raise VelesError(
            f"non-processor plugin {package.plugin_id} cannot use ProcessorPlugin"
        )
    return plugin


def _identifier(value: str, label: str) -> None:
    if not value.isascii() or not value.isidentifier():
        raise VelesError(f"{label} must be an ASCII identifier: {value!r}")


def _sequence(values, label: str) -> tuple:
    if not isinstance(values, (tuple, list)):
        raise VelesError(f"{label} must be a sequence")
    return tuple(values)


def _strings(values, label: str) -> tuple[str, ...]:
    result = _sequence(values, label)
    if not all(isinstance(value, str) and value for value in result):
        raise VelesError(f"{label} must contain nonempty strings")
    return result


def _paths(values, label: str) -> tuple[Path, ...]:
    result = _sequence(values, label)
    if not all(isinstance(value, Path) for value in result):
        raise VelesError(f"{label} must contain Path values")
    return result


class PluginRegistry:
    def __init__(self, catalog: PluginCatalog, selected: tuple[SelectedPlugin, ...]):
        self.catalog = catalog
        self.plugins: tuple[SelectedPlugin, ...] | tuple[ResolvedPlugin, ...] = selected
        self._configured = False
        self._build_dir = CACHE_DIR.resolve()

    @classmethod
    def select(cls, toml_cfg: dict, catalog: PluginCatalog) -> "PluginRegistry":
        selections = cls._selected_plugin_ids(toml_cfg)
        ids = [f"{category}.{name}" for category, name in selections]
        duplicate = next((item for item in ids if ids.count(item) > 1), None)
        if duplicate is not None:
            raise VelesError(f"plugin {duplicate} is selected more than once")

        packages = [catalog.require(plugin_id) for plugin_id in ids]

        selected: list[SelectedPlugin] = []
        for package in packages:
            plugin = load_builtin_plugin(package)
            try:
                schema = plugin.schema()
            except VelesError as exc:
                raise VelesError(
                    f"plugin {package.plugin_id} schema failed: {exc}", exc.exit_code
                ) from exc
            if not isinstance(schema, ConfigSchema):
                raise VelesError(
                    f"plugin {package.plugin_id} schema() must return ConfigSchema"
                )
            selected.append(SelectedPlugin(package, plugin, schema))
        return cls(catalog, tuple(selected))

    @staticmethod
    def _selected_plugin_ids(toml_cfg: dict) -> list[tuple[str, str]]:
        cfg = toml_cfg["plugins"]
        result = [("arsenal", str(name)) for name in cfg.get("arsenal", [])]
        result.extend(("pipeline", str(name)) for name in cfg.get("pipeline", []))
        result.extend(
            [
                ("delivery", str(cfg["delivery"])),
                ("processor", str(cfg["processor"])),
                ("injection", str(cfg["injection"])),
                ("output", str(cfg["output"])),
            ]
        )
        return result

    def combined_schema(self, core_schema: ConfigSchema) -> ConfigSchema:
        return ConfigSchema.combine(
            [
                ("core", core_schema),
                *[(plugin.plugin_id, plugin.schema) for plugin in self.plugins],
            ]
        )

    def configure(self, config: ResolvedConfig, build_dir: Path | None = None) -> None:
        if self._configured:
            raise RuntimeError("plugin registry has already been configured")
        processor = self.processor
        if not isinstance(processor.plugin, ProcessorPlugin):
            raise RuntimeError("registry processor does not implement ProcessorPlugin")
        payload_type = config.require("build.payload_type", str)
        supported = processor.plugin.supported_payload_types
        if payload_type not in supported:
            raise VelesError(
                f"processor {processor.plugin_id} does not support payload type "
                f"{payload_type!r}; supported types: {', '.join(supported)}"
            )
        self._build_dir = (build_dir or CACHE_DIR).resolve()
        resolved: list[ResolvedPlugin] = []
        for selected in self.plugins:
            context = ConfigureContext(config, self._build_dir)
            try:
                dynamic = selected.plugin.configure(context)
            except VelesError as exc:
                raise VelesError(
                    f"plugin {selected.plugin_id} configuration failed: {exc}",
                    exc.exit_code,
                ) from exc
            plan = self._normalize_plan(selected, dynamic)
            resolved.append(
                ResolvedPlugin(
                    selected.package,
                    selected.plugin,
                    selected.schema,
                    plan,
                )
            )
        resolved_plugins = tuple(resolved)
        self._validate_plans(resolved_plugins)
        self.plugins = resolved_plugins
        self._configured = True

    def _normalize_plan(
        self, plugin: SelectedPlugin, dynamic: PluginPlan
    ) -> PluginPlan:
        if not isinstance(dynamic, PluginPlan):
            raise VelesError(
                f"plugin {plugin.plugin_id} configure() must return PluginPlan"
            )
        if plugin.category == "pipeline":
            if not isinstance(dynamic, PipelinePluginPlan):
                raise VelesError(
                    f"pipeline plugin {plugin.plugin_id} must return PipelinePluginPlan"
                )
        elif plugin.category == "output":
            if not isinstance(dynamic, OutputPluginPlan):
                raise VelesError(
                    f"output plugin {plugin.plugin_id} must return OutputPluginPlan"
                )
        elif isinstance(dynamic, (PipelinePluginPlan, OutputPluginPlan)):
            raise VelesError(f"plugin {plugin.plugin_id} must return PluginPlan")
        static_sources = tuple(path.resolve() for path in plugin.package.sources)
        static_includes = tuple(path.resolve() for path in plugin.package.include_dirs)
        sources = _paths(dynamic.sources, f"plugin {plugin.plugin_id} sources")
        includes = _paths(
            dynamic.include_dirs, f"plugin {plugin.plugin_id} include directories"
        )
        libraries = _strings(dynamic.libraries, f"plugin {plugin.plugin_id} libraries")
        link_inputs = _paths(
            dynamic.link_inputs, f"plugin {plugin.plugin_id} link inputs"
        )

        definitions = _sequence(
            dynamic.defines, f"plugin {plugin.plugin_id} definitions"
        )
        for definition in definitions:
            if not isinstance(definition, CDefine):
                raise VelesError(
                    f"plugin {plugin.plugin_id} definitions must be CDefine values"
                )
            _identifier(definition.name, f"plugin {plugin.plugin_id} C define")

        generators: list[GeneratorPlan] = []
        for generator in _sequence(
            dynamic.generators, f"plugin {plugin.plugin_id} generators"
        ):
            if not isinstance(generator, GeneratorPlan):
                raise VelesError(
                    f"plugin {plugin.plugin_id} generators must be GeneratorPlan values"
                )
            if not isinstance(generator.name, str) or not generator.name:
                raise VelesError(f"plugin {plugin.plugin_id} generator name is invalid")
            outputs = _paths(
                generator.outputs,
                f"generator {plugin.plugin_id}:{generator.name} outputs",
            )
            tools = _strings(
                generator.required_tools,
                f"generator {plugin.plugin_id}:{generator.name} tools",
            )
            if not callable(generator.run):
                raise VelesError(
                    f"generator {plugin.plugin_id}:{generator.name} is not callable"
                )
            generators.append(replace(generator, outputs=outputs, required_tools=tools))
        generator_names = [generator.name for generator in generators]
        if len(generator_names) != len(set(generator_names)):
            raise VelesError(f"plugin {plugin.plugin_id} has duplicate generator names")

        if dynamic.instance_values is not None and not callable(
            dynamic.instance_values
        ):
            raise VelesError(
                f"plugin {plugin.plugin_id} instance value contributor is not callable"
            )

        if isinstance(dynamic, PipelinePluginPlan):
            pipeline = dynamic.pipeline_stage
            if not isinstance(pipeline, PipelineStagePlan):
                raise VelesError(
                    f"plugin {plugin.plugin_id} pipeline stage is not a PipelineStagePlan"
                )
            _identifier(pipeline.name, f"plugin {plugin.plugin_id} pipeline stage")
            _identifier(
                pipeline.decode_function,
                f"plugin {plugin.plugin_id} pipeline decoder",
            )
            if not callable(pipeline.prepare):
                raise VelesError(
                    f"plugin {plugin.plugin_id} pipeline prepare callback is not callable"
                )

        output = dynamic.output if isinstance(dynamic, OutputPluginPlan) else None
        if output is not None:
            if not isinstance(output, OutputPlan):
                raise VelesError(
                    f"plugin {plugin.plugin_id} output is not an OutputPlan"
                )
            from buildtools.core.api import DllCore, ExeCore

            accepted = _strings(
                output.accepted_core_formats,
                f"plugin {plugin.plugin_id} accepted core formats",
            )
            if not accepted or len(accepted) != len(set(accepted)):
                raise VelesError(
                    f"plugin {plugin.plugin_id} must accept unique core formats"
                )
            unknown_formats = sorted(set(accepted) - {"exe", "dll", "shellcode"})
            if unknown_formats:
                raise VelesError(
                    f"plugin {plugin.plugin_id} accepts unknown core formats: "
                    f"{', '.join(unknown_formats)}"
                )
            if output.core is not None and not isinstance(
                output.core, (ExeCore, DllCore)
            ):
                raise VelesError(
                    f"plugin {plugin.plugin_id} native core customization is invalid"
                )
            artifact_name = output.artifact_name
            if artifact_name is not None and (
                not isinstance(artifact_name, str)
                or Path(artifact_name).name != artifact_name
                or artifact_name in {"", ".", ".."}
            ):
                raise VelesError(
                    f"plugin {plugin.plugin_id} output artifact name is invalid"
                )
            companion_files: list[PublishedFile] = []
            for published in _sequence(
                output.companion_files,
                f"plugin {plugin.plugin_id} companion files",
            ):
                if not isinstance(published, PublishedFile):
                    raise VelesError(
                        f"plugin {plugin.plugin_id} companion files must be "
                        "PublishedFile values"
                    )
                if not isinstance(published.source, Path) or not isinstance(
                    published.destination, Path
                ):
                    raise VelesError(
                        f"plugin {plugin.plugin_id} published file paths are invalid"
                    )
                source = published.source.resolve()
                destination = published.destination
                if not source.is_file():
                    raise VelesError(
                        f"plugin {plugin.plugin_id} published file does not exist: "
                        f"{source}"
                    )
                if (
                    destination.is_absolute()
                    or not destination.parts
                    or ".." in destination.parts
                    or destination.name in {"", ".", ".."}
                ):
                    raise VelesError(
                        f"plugin {plugin.plugin_id} published destination is invalid: "
                        f"{destination}"
                    )
                companion_files.append(PublishedFile(source, destination))
            if not isinstance(output.summary, Mapping):
                raise VelesError(
                    f"plugin {plugin.plugin_id} output summary must be a mapping"
                )
            summary = dict(output.summary)
            if not all(
                isinstance(key, str) and isinstance(value, str)
                for key, value in summary.items()
            ):
                raise VelesError(
                    f"plugin {plugin.plugin_id} output summary must contain strings"
                )
            output = replace(
                output,
                accepted_core_formats=accepted,
                companion_files=tuple(companion_files),
                summary=MappingProxyType(summary),
            )

        requires = _strings(dynamic.requires, f"plugin {plugin.plugin_id} requirements")
        for dependency in requires:
            _plugin_id(dependency, f"plugin {plugin.plugin_id} dependency")
        hooks = _sequence(dynamic.hooks, f"plugin {plugin.plugin_id} hooks")
        for hook in hooks:
            if not isinstance(hook, Hook) or hook.event not in HOOK_EVENTS:
                raise VelesError(
                    f"plugin {plugin.plugin_id} declares an unknown hook event"
                )
            _identifier(hook.function, f"plugin {plugin.plugin_id} hook function")
            if type(hook.order) is not int:
                raise VelesError(
                    f"plugin {plugin.plugin_id} hook order must be an integer"
                )
        if len(set(requires)) != len(requires):
            raise VelesError(
                f"plugin {plugin.plugin_id} declares duplicate dependencies"
            )
        if len({hook.event for hook in hooks}) != len(hooks):
            raise VelesError(
                f"plugin {plugin.plugin_id} registers an event more than once"
            )

        normalized = replace(
            dynamic,
            sources=tuple(dict.fromkeys((*static_sources, *sources))),
            include_dirs=tuple(dict.fromkeys((*static_includes, *includes))),
            libraries=libraries,
            defines=definitions,
            instance_values=dynamic.instance_values,
            generators=tuple(generators),
            link_inputs=link_inputs,
            requires=requires,
            hooks=hooks,
        )
        if isinstance(normalized, OutputPluginPlan):
            assert output is not None
            normalized = replace(normalized, output=output)
        return normalized

    def _validate_plans(self, plugins: tuple[ResolvedPlugin, ...]) -> None:
        stages: dict[str, str] = {}
        definitions: dict[str, str] = {}
        generated_outputs: dict[Path, str] = {}
        hook_symbols: dict[str, str] = {}
        for plugin in plugins:
            plan = plugin.plan
            for source in plan.sources:
                if not source.is_file():
                    raise VelesError(
                        f"plugin {plugin.plugin_id} source does not exist: {source}"
                    )
            for include_dir in plan.include_dirs:
                if not include_dir.is_dir():
                    raise VelesError(
                        f"plugin {plugin.plugin_id} include directory does not exist: "
                        f"{include_dir}"
                    )
            if isinstance(plan, PipelinePluginPlan):
                stage = plan.pipeline_stage
                expected = plugin.plugin_id.split(".", 1)[1]
                if stage.name != expected:
                    raise VelesError(
                        f"pipeline plugin {plugin.plugin_id} declared stage "
                        f"{stage.name!r}; expected {expected!r}"
                    )
                previous = stages.get(stage.name)
                if previous is not None:
                    raise VelesError(
                        f"pipeline stage {stage.name!r} is provided by "
                        f"both {previous} and {plugin.plugin_id}"
                    )
                stages[stage.name] = plugin.plugin_id
                if plan.instance_values is not None:
                    raise VelesError(
                        f"pipeline plugin {plugin.plugin_id} must contribute "
                        "artifact-dependent instance values through its prepared stage"
                    )

            for name in (definition.name for definition in plan.defines):
                previous = definitions.get(name)
                if previous is not None:
                    raise VelesError(
                        f"C define {name!r} is emitted by both {previous} "
                        f"and {plugin.plugin_id}"
                    )
                definitions[name] = plugin.plugin_id

            for generator in plan.generators:
                if not generator.outputs:
                    raise VelesError(
                        f"generator {plugin.plugin_id}:{generator.name} declares no outputs"
                    )
                owner = f"{plugin.plugin_id}:{generator.name}"
                for output in generator.outputs:
                    resolved_output = output.resolve()
                    previous = generated_outputs.get(resolved_output)
                    if previous is not None:
                        raise VelesError(
                            f"generator output {output} is declared by both "
                            f"{previous} and {owner}"
                        )
                    if not resolved_output.is_relative_to(self._build_dir):
                        raise VelesError(
                            f"generator {owner} output must be under "
                            f"{self._build_dir}: {output}"
                        )
                    generated_outputs[resolved_output] = owner

        selected_ids = {plugin.plugin_id for plugin in plugins}
        for plugin in plugins:
            for dependency in plugin.plan.requires:
                if dependency == plugin.plugin_id:
                    raise VelesError(f"plugin {plugin.plugin_id} depends on itself")
            for dependency in plugin.plan.requires:
                if dependency not in selected_ids:
                    raise VelesError(
                        f"plugin {plugin.plugin_id} requires {dependency}; select it in the profile"
                    )
        for plugin in plugins:
            for hook in plugin.plan.hooks:
                previous = hook_symbols.get(hook.function)
                if previous is not None and previous != plugin.plugin_id:
                    raise VelesError(
                        f"hook symbol {hook.function} is declared by both "
                        f"{previous} and {plugin.plugin_id}"
                    )
                hook_symbols[hook.function] = plugin.plugin_id
            for link_input in plugin.plan.link_inputs:
                resolved = link_input.resolve()
                if not link_input.is_file() and resolved not in generated_outputs:
                    raise VelesError(
                        f"plugin {plugin.plugin_id} link input is neither an existing "
                        f"file nor a declared generator output: {link_input}"
                    )

    def _resolved(self) -> tuple[ResolvedPlugin, ...]:
        if not self._configured:
            raise RuntimeError("plugin registry has not been configured")
        return self.plugins  # type: ignore[return-value]

    @property
    def processor(self) -> SelectedPlugin:
        return next(plugin for plugin in self.plugins if plugin.category == "processor")

    @property
    def output(self) -> ResolvedPlugin:
        return next(
            plugin for plugin in self._resolved() if plugin.category == "output"
        )

    def selected_ids(self) -> set[str]:
        return {plugin.plugin_id for plugin in self.plugins}

    def plugin_selections(self) -> tuple[tuple[str, bool], ...]:
        selected = self.selected_ids()
        return tuple(
            (plugin_id, plugin_id in selected) for plugin_id in self.catalog.plugins
        )

    def hooks(self, event: str) -> tuple[tuple[str, Hook], ...]:
        if event not in HOOK_EVENTS:
            raise ValueError(f"unknown hook event: {event}")
        registered = (
            (plugin.plugin_id, hook)
            for plugin in self._resolved()
            for hook in plugin.plan.hooks
            if hook.event == event
        )
        return tuple(sorted(registered, key=lambda item: (item[1].order, item[0])))

    def output_plan(self) -> OutputPlan:
        plan = self.output.plan
        if not isinstance(plan, OutputPluginPlan):
            raise RuntimeError("registry has no configured output plan")
        return plan.output

    def definition_owners(self) -> tuple[tuple[str, str], ...]:
        return tuple(
            (definition.name, plugin.plugin_id)
            for plugin in self._resolved()
            for definition in plugin.plan.defines
        )

    def _prepare_pipeline(
        self,
        config: ResolvedConfig,
        require_reproducible: bool,
        selected_names: tuple[str, ...] | None = None,
    ) -> tuple[Mapping[str, PreparedPipelineStage], tuple[str, ...]]:
        stages: dict[str, PreparedPipelineStage] = {}
        order: list[str] = []
        for plugin in self._resolved():
            plugin_plan = plugin.plan
            if not isinstance(plugin_plan, PipelinePluginPlan):
                continue
            stage = plugin_plan.pipeline_stage
            if selected_names is not None and stage.name not in selected_names:
                continue
            try:
                prepared = stage.prepare(config, require_reproducible)
            except VelesError as exc:
                raise VelesError(
                    f"plugin {plugin.plugin_id} pipeline preparation failed: {exc}",
                    exc.exit_code,
                ) from exc
            if not isinstance(prepared, PreparedPipelineStage) or not callable(
                prepared.encode
            ):
                raise VelesError(
                    f"plugin {plugin.plugin_id} returned an invalid prepared pipeline stage"
                )
            values = self._validate_instance_values(
                prepared.instance_values,
                f"plugin {plugin.plugin_id} prepared instance values",
            )
            stages[stage.name] = replace(
                prepared, instance_values=MappingProxyType(values)
            )
            order.append(stage.name)
        return MappingProxyType(stages), tuple(order)

    def prepare_artifact(self, config: ResolvedConfig) -> PreparedArtifact:
        definitions = tuple(
            definition
            for plugin in self._resolved()
            for definition in plugin.plan.defines
        )
        stages, order = self._prepare_pipeline(config, False)
        return PreparedArtifact(definitions, stages, order)

    def prepare_external_pipeline(
        self, config: ResolvedConfig, stages: tuple[str, ...]
    ) -> PreparedArtifact:
        prepared, _ = self._prepare_pipeline(config, True, stages)
        return PreparedArtifact((), prepared, stages)

    @staticmethod
    def _validate_instance_values(values, label: str) -> dict[str, bytes]:
        if not isinstance(values, Mapping):
            raise VelesError(f"{label} must be a mapping")
        result: dict[str, bytes] = {}
        allowed = set(
            "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._-"
        )
        for key, value in values.items():
            if (
                not isinstance(key, str)
                or not key
                or not key.isascii()
                or len(key) > 128
                or any(character not in allowed for character in key)
            ):
                raise VelesError(f"{label} contains invalid key {key!r}")
            if not isinstance(value, bytes):
                raise VelesError(f"{label} value for {key!r} must be bytes")
            if len(value) > 1024 * 1024:
                raise VelesError(f"{label} value for {key!r} exceeds 1 MiB")
            result[key] = value
        return result

    def pack_instance_values(
        self, config: ResolvedConfig, artifact: PreparedArtifact
    ) -> Mapping[str, bytes]:
        values: dict[str, bytes] = {}
        owners: dict[str, str] = {}
        for plugin in self._resolved():
            contributed: Mapping[str, bytes]
            if isinstance(plugin.plan, PipelinePluginPlan):
                stage = plugin.plan.pipeline_stage
                contributed = artifact.pipeline_stages[stage.name].instance_values
            elif plugin.plan.instance_values is not None:
                try:
                    contributed = plugin.plan.instance_values(config)
                except VelesError as exc:
                    raise VelesError(
                        f"plugin {plugin.plugin_id} instance contribution failed: {exc}",
                        exc.exit_code,
                    ) from exc
            else:
                continue
            checked = self._validate_instance_values(
                contributed, f"plugin {plugin.plugin_id} instance values"
            )
            for key, value in checked.items():
                previous = owners.get(key)
                if previous is not None:
                    raise VelesError(
                        f"instance key {key!r} is contributed by both {previous} "
                        f"and {plugin.plugin_id}"
                    )
                if len(values) >= 1024:
                    raise VelesError("instance value count exceeds 1024")
                owners[key] = plugin.plugin_id
                values[key] = value
        return MappingProxyType(values)

    def libraries(self) -> tuple[str, ...]:
        return tuple(
            library for plugin in self._resolved() for library in plugin.plan.libraries
        )

    def link_inputs(self) -> tuple[Path, ...]:
        return tuple(
            path for plugin in self._resolved() for path in plugin.plan.link_inputs
        )

    def required_tools(self) -> tuple[str, ...]:
        tools = [
            tool
            for plugin in self._resolved()
            for generator in plugin.plan.generators
            for tool in generator.required_tools
        ]
        output = self.output_plan()
        tools.extend(
            tool for transform in output.transforms for tool in transform.required_tools
        )
        return tuple(dict.fromkeys(tools))

    def generators(self) -> list[tuple[ResolvedPlugin, GeneratorPlan]]:
        return [
            (plugin, generator)
            for plugin in self._resolved()
            for generator in plugin.plan.generators
        ]

    def pipeline_plugins(self) -> tuple[ResolvedPlugin, ...]:
        return tuple(
            plugin
            for plugin in self._resolved()
            if isinstance(plugin.plan, PipelinePluginPlan)
        )

    def run_generators(
        self,
        config: ResolvedConfig,
        artifact: PreparedArtifact,
        tools: Mapping[str, str],
        verbosity: int,
    ) -> None:
        for plugin, generator in self.generators():
            missing_tools = [
                name for name in generator.required_tools if name not in tools
            ]
            if missing_tools:
                raise VelesError(
                    f"generator {plugin.plugin_id}:{generator.name} has unresolved tools: "
                    + ", ".join(missing_tools)
                )
            context = GenerateContext(
                config=config,
                outputs=generator.outputs,
                tools=MappingProxyType(
                    {name: tools[name] for name in generator.required_tools}
                ),
                encode_pipeline=artifact.encode_pipeline,
                verbosity=verbosity,
            )
            try:
                generator.run(context)
            except VelesError as exc:
                raise VelesError(
                    f"generator {plugin.plugin_id}:{generator.name} failed: {exc}",
                    exc.exit_code,
                ) from exc
            missing = [output for output in generator.outputs if not output.is_file()]
            if missing:
                raise VelesError(
                    f"generator {plugin.plugin_id}:{generator.name} did not produce: "
                    + ", ".join(str(path) for path in missing)
                )
