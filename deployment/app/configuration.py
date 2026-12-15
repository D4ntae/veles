from __future__ import annotations

import functools
import re
from pathlib import Path
from typing import Any

import tomllib

from build_options import CORE_SCHEMA
from buildtools import ROOT
from buildtools.config import flatten_config
from buildtools.plugins import PluginCatalog, ProcessorPlugin, load_builtin_plugin
from buildtools.schema import (
    CategoryUI,
    Condition,
    ConfigConstraint,
    ConfigField,
    ConfigSchema,
    constraint_errors,
)

_TYPE_NAMES = {
    str: "string",
    bool: "boolean",
    int: "integer",
    Path: "path",
    tuple: "array",
}


def _json_value(value: Any) -> Any:
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, tuple):
        return [_json_value(item) for item in value]
    return value


def _title(key: str) -> str:
    return key.rsplit(".", 1)[-1].replace("_", " ").capitalize()


def _serialize_condition(condition: Condition | None) -> dict[str, Any] | None:
    if condition is None:
        return None
    return {
        "path": condition.path,
        "operator": condition.operator,
        "value": _json_value(condition.value),
    }


def _serialize_constraint(constraint: ConfigConstraint) -> dict[str, Any]:
    descriptor = {
        "kind": constraint.kind,
        "paths": list(constraint.paths),
        "message": constraint.message,
        "errorPath": constraint.error_path,
    }
    when = _serialize_condition(constraint.when)
    if when is not None:
        descriptor["when"] = when
    return descriptor


def _serialize_category(category: CategoryUI) -> dict[str, Any]:
    return {
        "id": category.id,
        "label": category.label,
        "title": category.title,
        "description": category.description,
        "selection": category.selection,
        "default": _json_value(category.default),
        "order": category.order,
        "configPath": category.config_path,
    }


def _validate_generated_schema(
    categories: list[dict[str, Any]],
    plugins: list[dict[str, Any]],
    fields: list[dict[str, Any]],
    constraints: list[dict[str, Any]],
) -> None:
    category_ids = [category["id"] for category in categories]
    if len(category_ids) != len(set(category_ids)):
        raise TypeError("configuration UI category IDs must be unique")
    known_categories = set(category_ids)
    known_plugins = {plugin["id"] for plugin in plugins}
    for plugin in plugins:
        if plugin["category"] not in known_categories:
            raise TypeError(f"plugin {plugin['id']} has no configuration UI category")
    for category in categories:
        default = category["default"]
        defaults = default if isinstance(default, list) else [default]
        for name in defaults:
            if name is not None and f"{category['id']}.{name}" not in known_plugins:
                raise TypeError(
                    f"category {category['id']} has unknown default plugin {name!r}"
                )

    field_paths = {field["tomlPath"] for field in fields}
    condition_paths = field_paths | {
        category["configPath"]
        for category in categories
        if category["configPath"] is not None
    }
    for field in fields:
        for key in ("visibleWhen", "requiredWhen"):
            condition = field.get(key)
            if condition is not None and condition["path"] not in condition_paths:
                raise TypeError(
                    f"field {field['key']} references unknown condition path {condition['path']}"
                )
    for constraint in constraints:
        unknown = set(constraint["paths"]) - field_paths
        if unknown:
            raise TypeError(
                f"constraint {constraint['errorPath']} references unknown fields: {sorted(unknown)}"
            )
        when = constraint.get("when")
        if when is not None and when["path"] not in condition_paths:
            raise TypeError(
                f"constraint {constraint['errorPath']} references unknown condition path {when['path']}"
            )


def serialize_field(field: ConfigField, owner: str) -> dict[str, Any]:
    try:
        field_type = _TYPE_NAMES[field.value_type]
    except KeyError as exc:
        raise TypeError(
            f"unsupported GUI field type for {field.key}: {field.value_type}"
        ) from exc

    ui = field.ui
    descriptor: dict[str, Any] = {
        "key": field.key,
        "tomlPath": field.key,
        "owner": owner,
        "label": ui.label or _title(field.key),
        "type": field_type,
        "description": field.description,
        "required": field.required,
        "secret": field.secret,
        "minimum": field.minimum,
        "maximum": field.maximum,
        "choices": (
            [
                {"value": _json_value(value), "label": label}
                for value, label in field.choices.items()
            ]
            if field.choices is not None
            else None
        ),
    }
    if not field.required:
        descriptor["default"] = _json_value(field.default)
    if field.value_type is Path:
        descriptor["format"] = ui.format or "file-upload"
    for key, value in (
        ("widget", ui.widget),
        ("format", ui.format),
        ("placeholder", ui.placeholder),
        ("pattern", ui.pattern),
        ("accept", ui.accept),
        ("fileOptionsEndpoint", ui.file_options_endpoint),
        ("section", ui.section),
    ):
        if value is not None:
            descriptor[key] = value
    visible_when = _serialize_condition(ui.visible_when)
    required_when = _serialize_condition(ui.required_when)
    if visible_when is not None:
        descriptor["visibleWhen"] = visible_when
    if required_when is not None:
        descriptor["requiredWhen"] = required_when
    return descriptor


@functools.lru_cache(maxsize=1)
def schema_document() -> dict[str, Any]:
    catalog = PluginCatalog.discover()
    plugins: list[dict[str, Any]] = []
    constraints = list(CORE_SCHEMA.constraints)
    fields = [serialize_field(field, "core") for field in CORE_SCHEMA.fields]

    for plugin_id, package in sorted(catalog.plugins.items()):
        plugin = load_builtin_plugin(package)
        schema = plugin.schema()
        if not isinstance(schema, ConfigSchema):
            raise TypeError(f"plugin {plugin_id} schema() must return ConfigSchema")
        plugin_fields = [serialize_field(field, plugin_id) for field in schema.fields]
        fields.extend(plugin_fields)
        constraints.extend(schema.constraints)
        descriptor = {
            "id": plugin_id,
            "name": package.name,
            "description": package.description,
            "category": package.category,
            "fieldKeys": [field["key"] for field in plugin_fields],
        }
        if isinstance(plugin, ProcessorPlugin):
            descriptor["supportedPayloadTypes"] = list(plugin.supported_payload_types)
        plugins.append(descriptor)

    passes = sorted(path.stem for path in (ROOT / "llvm-passes").glob("*.so"))
    if CORE_SCHEMA.ui is None:
        raise TypeError("core configuration schema must declare SchemaUI")
    categories = sorted(
        (_serialize_category(category) for category in CORE_SCHEMA.ui.categories),
        key=lambda category: category["order"],
    )
    serialized_constraints = [_serialize_constraint(item) for item in constraints]
    _validate_generated_schema(categories, plugins, fields, serialized_constraints)

    initial: dict[str, Any] = {}
    for category in categories:
        if category["configPath"] is not None:
            set_toml_value(initial, category["configPath"], category["default"])
    for field in fields:
        if "default" in field and field["default"] is not None:
            set_toml_value(initial, field["tomlPath"], field["default"])
    return {
        "version": 1,
        "plugins": plugins,
        "fields": fields,
        "categories": categories,
        "constraints": serialized_constraints,
        "initialConfiguration": initial,
        "llvmPasses": passes,
    }


def validate_constraints(
    profile: dict[str, Any], present_paths: set[str] | None = None
) -> dict[str, str]:
    constraints = (
        ConfigConstraint(
            kind=item["kind"],
            paths=tuple(item["paths"]),
            message=item["message"],
            error_path=item["errorPath"],
            when=Condition(**item["when"]) if item.get("when") else None,
        )
        for item in schema_document()["constraints"]
    )
    return constraint_errors(constraints, flatten_config(profile), present_paths)


def upload_field_allowed(path: str) -> bool:
    return any(
        field["tomlPath"] == path
        and field["type"] == "path"
        and field.get("format") == "file-upload"
        for field in schema_document()["fields"]
    )


def load_profile(path: Path) -> dict[str, Any]:
    with path.open("rb") as profile_file:
        return tomllib.load(profile_file)


def set_toml_value(profile: dict[str, Any], dotted_path: str, value: Any) -> None:
    parts = dotted_path.split(".")
    current = profile
    for part in parts[:-1]:
        child = current.get(part)
        if child is None:
            child = {}
            current[part] = child
        if not isinstance(child, dict):
            raise ValueError(f"configuration path conflicts at {part!r}")
        current = child
    current[parts[-1]] = value


def strip_nulls(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            key: strip_nulls(item) for key, item in value.items() if item is not None
        }
    if isinstance(value, list):
        return [strip_nulls(item) for item in value if item is not None]
    return value


def safe_input_suffix(filename: str | None) -> str:
    if not filename:
        return ""
    suffix = Path(filename).suffix.lower()
    return suffix if re.fullmatch(r"\.[a-z0-9]{1,8}", suffix) else ""
