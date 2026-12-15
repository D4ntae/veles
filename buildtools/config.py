from __future__ import annotations

import difflib
from pathlib import Path
from types import MappingProxyType
from typing import Any

import tomllib

from buildtools import CONFIG_TOML, ROOT
from buildtools.console import BOLD, CYAN, DIM, GREEN, RESET
from buildtools.errors import VelesError
from buildtools.schema import (
    ConfigSchema,
    ConfigSource,
    ResolvedConfig,
    constraint_errors,
)


_BOOTSTRAP_PATHS = {
    "plugins.arsenal",
    "plugins.delivery",
    "plugins.injection",
    "plugins.processor",
    "plugins.output",
    "plugins.pipeline",
}

_PAYLOAD_FORMATS_BY_SUFFIX = {
    ".exe": "exe",
    ".dll": "dll",
    ".bin": "shellcode",
    ".raw": "shellcode",
}


def detect_payload_format(path: str | Path | None) -> str | None:
    if path is None:
        return None
    return _PAYLOAD_FORMATS_BY_SUFFIX.get(Path(path).suffix.lower())


def load_toml(path: Path | None = None) -> dict:
    path = path or CONFIG_TOML
    try:
        path = path.expanduser().resolve()
        with path.open("rb") as config_file:
            data = tomllib.load(config_file)
    except FileNotFoundError as exc:
        raise VelesError(
            f"config file not found: {path}\n"
            "       copy build.example.toml to build.toml and edit it"
        ) from exc
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise VelesError(f"failed to read configuration {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise VelesError(f"configuration root must be a TOML table: {path}")
    return data


def validate_bootstrap(toml_cfg: dict) -> None:
    plugins = toml_cfg.get("plugins")
    if not isinstance(plugins, dict):
        raise VelesError("build configuration must define [plugins]")
    arsenal = plugins.get("arsenal", [])
    if not isinstance(arsenal, list) or not all(
        isinstance(value, str) for value in arsenal
    ):
        raise VelesError("[plugins].arsenal must be an array of strings")
    for key in ("delivery", "processor", "injection", "output"):
        if not isinstance(plugins.get(key), str) or not plugins[key]:
            raise VelesError(f"[plugins].{key} is required and must be a string")
    pipeline = plugins.get("pipeline", [])
    if not isinstance(pipeline, list) or not all(
        isinstance(value, str) for value in pipeline
    ):
        raise VelesError("[plugins].pipeline must be an array of strings")


def flatten_config(value: dict, prefix: str = "") -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, item in value.items():
        path = f"{prefix}.{key}" if prefix else str(key)
        if isinstance(item, dict):
            result.update(flatten_config(item, path))
        else:
            result[path] = item
    return result


def resolve_config(
    toml_cfg: dict,
    schema: ConfigSchema,
    cli_overrides: dict[str, Any],
) -> ResolvedConfig:
    flat = flatten_config(toml_cfg)
    allowed = {field.key for field in schema.fields} | _BOOTSTRAP_PATHS
    table_paths: set[str] = set()

    def collect_tables(value: dict, prefix: str = "") -> None:
        for key, item in value.items():
            path = f"{prefix}.{key}" if prefix else str(key)
            if isinstance(item, dict):
                table_paths.add(path)
                collect_tables(item, path)

    collect_tables(toml_cfg)
    allowed_tables = {
        ".".join(path.split(".")[:index])
        for path in allowed
        for index in range(1, len(path.split(".")))
    }
    unknown = sorted(set(flat) - allowed)
    unknown_tables = sorted(table_paths - allowed_tables)
    if unknown or unknown_tables:
        details = []
        for path in [*unknown_tables, *unknown]:
            suggestion = difflib.get_close_matches(path, sorted(allowed), n=1)
            suffix = f"; did you mean {suggestion[0]!r}?" if suggestion else ""
            details.append(f"       {path!r}{suffix}")
        raise VelesError("unknown configuration option(s)\n" + "\n".join(details))

    values: dict[str, Any] = {}
    sources: dict[str, ConfigSource] = {}
    for config_field in schema.fields:
        if not config_field.required:
            try:
                # None defaults explicitly represent optional, unset fields.
                values[config_field.key] = (
                    None
                    if config_field.default is None
                    else config_field.validate(config_field.default)
                )
            except ValueError as exc:
                raise VelesError(
                    f"invalid default for {config_field.key}: {exc}"
                ) from exc
            sources[config_field.key] = "default"
        if config_field.key in flat:
            raw = flat[config_field.key]
            try:
                values[config_field.key] = config_field.validate(raw)
            except ValueError as exc:
                raise VelesError(f"{config_field.key}: {exc}") from exc
            sources[config_field.key] = "toml"
        if (
            config_field.key in cli_overrides
            and cli_overrides[config_field.key] is not None
        ):
            raw = cli_overrides[config_field.key]
            try:
                values[config_field.key] = config_field.validate(raw)
            except ValueError as exc:
                flag = config_field.cli_flag or config_field.key
                raise VelesError(f"--{flag}: {exc}") from exc
            sources[config_field.key] = "cli"
        if config_field.required and config_field.key not in values:
            raise VelesError(
                f"required configuration value is missing: {config_field.key}"
            )
    if any(field.key == "payload.format" for field in schema.fields):
        payload_path = (
            cli_overrides.get("payload.path")
            if cli_overrides.get("payload.path") is not None
            else flat.get("payload.path")
        )
        detected_format = detect_payload_format(payload_path)
        configured_format = values.get("payload.format")
        if detected_format is not None:
            if configured_format not in (None, detected_format):
                raise VelesError(
                    f"payload.format must be {detected_format!r} for "
                    f"{Path(payload_path).suffix.lower()} payloads"
                )
            values["payload.format"] = detected_format
            sources["payload.format"] = (
                "cli" if cli_overrides.get("payload.path") is not None else "toml"
            )
        elif configured_format is None:
            suffix = (
                Path(payload_path).suffix.lower() if payload_path is not None else ""
            )
            detail = f" for extension {suffix!r}" if suffix else ""
            raise VelesError(
                "payload.format must be specified manually"
                f"{detail}; automatic detection supports .exe, .dll, .bin, and .raw"
            )

    errors = constraint_errors(schema.constraints, {**flat, **values})
    if errors:
        raise VelesError(
            "invalid configuration\n"
            + "\n".join(f"       {path}: {message}" for path, message in errors.items())
        )
    return ResolvedConfig(MappingProxyType(values), MappingProxyType(sources), schema)


def print_config(
    config: ResolvedConfig, registry=None, output_plan=None, *, color: bool = True
) -> None:
    bold, cyan, dim, green, reset = (
        (BOLD, CYAN, DIM, GREEN, RESET) if color else ("", "", "", "", "")
    )
    print(f"\n{bold}Build Configuration{reset}")
    print(cyan + "─" * 64 + reset)
    for config_field in config.schema.fields:
        if config_field.key not in config.values:
            continue
        value = config.values[config_field.key]
        if value is None or value == "":
            display = "(not set)"
        elif config_field.secret:
            display = "(set)"
        elif isinstance(value, Path):
            display = str(value)
        else:
            display = repr(value) if isinstance(value, (list, bool)) else str(value)
        source_label = config.sources.get(config_field.key, "unknown")
        print(f"  {bold}{config_field.key}{reset}")
        print(f"    {dim}{config_field.description}{reset}")
        print(f"    value  : {green}{display}{reset}")
        print(f"    source : {dim}{source_label}{reset}")

    if registry is not None:
        print(f"\n  {bold}plugins{reset}")
        for plugin in registry.plugins:
            try:
                location = plugin.path.relative_to(ROOT)
            except ValueError:
                location = plugin.path
            print(f"    {plugin.plugin_id:<32} {dim}{location}{reset}")
    if output_plan is not None:
        print(f"\n  {bold}output{reset}")
        compilation = output_plan.core.format if output_plan.core is not None else "?"
        print(f"    compilation : {green}{compilation}{reset}")
        print(
            f"    core format : {green}{config.require('payload.format', str)}{reset}"
        )
        if registry is not None:
            print(f"    packaging   : {green}{registry.output.plugin_id}{reset}")
        for key, value in output_plan.summary.items():
            print(f"    {key:<12}: {dim}{value}{reset}")
    print(cyan + "─" * 64 + reset + "\n")
