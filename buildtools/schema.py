from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Iterable, Literal, Mapping, Protocol

from buildtools.errors import VelesError


@dataclass(frozen=True)
class CDefine:
    name: str
    value: str | int | None = None

    def render(self) -> str:
        return (
            f"#define {self.name}"
            if self.value is None
            else f"#define {self.name} {self.value}"
        )


class CProjection(Protocol):
    def defines(self, value: Any) -> tuple[CDefine, ...]: ...

    def names(self) -> tuple[str, ...]: ...


@dataclass(frozen=True)
class EnumDefine:
    name: str
    values: Mapping[Any, int]

    def defines(self, value: Any) -> tuple[CDefine, ...]:
        return (CDefine(self.name, self.values[value]),)

    def names(self) -> tuple[str, ...]:
        return (self.name,)


@dataclass(frozen=True)
class FlagDefine:
    values: Mapping[Any, str]

    def defines(self, value: Any) -> tuple[CDefine, ...]:
        name = self.values.get(value)
        return (CDefine(name),) if name else ()

    def names(self) -> tuple[str, ...]:
        return tuple(name for name in self.values.values() if name)


@dataclass(frozen=True)
class IntDefine:
    name: str

    def defines(self, value: Any) -> tuple[CDefine, ...]:
        return (CDefine(self.name, int(value)),)

    def names(self) -> tuple[str, ...]:
        return (self.name,)


@dataclass(frozen=True)
class StringDefine:
    name: str

    def defines(self, value: Any) -> tuple[CDefine, ...]:
        return (CDefine(self.name, json.dumps(str(value))),)

    def names(self) -> tuple[str, ...]:
        return (self.name,)


_MISSING = object()


@dataclass(frozen=True)
class Condition:
    path: str
    operator: Literal["equals", "not-equals"]
    value: Any


@dataclass(frozen=True)
class FieldUI:
    label: str | None = None
    widget: str | None = None
    format: str | None = None
    placeholder: str | None = None
    pattern: str | None = None
    accept: str | None = None
    file_options_endpoint: str | None = None
    section: str | None = None
    visible_when: Condition | None = None
    required_when: Condition | None = None


@dataclass(frozen=True)
class ConfigConstraint:
    kind: Literal["any-of"]
    paths: tuple[str, ...]
    message: str
    error_path: str
    when: Condition | None = None


def constraint_errors(
    constraints: Iterable[ConfigConstraint],
    values: Mapping[str, Any],
    present_paths: set[str] | None = None,
) -> dict[str, str]:
    """Evaluate validity rules independently of UI visibility and transport."""
    present = present_paths or set()
    errors: dict[str, str] = {}
    for constraint in constraints:
        when = constraint.when
        if when is not None:
            matches = values.get(when.path) == when.value
            if when.operator == "not-equals":
                matches = not matches
            elif when.operator != "equals":
                _schema_error(f"unsupported condition operator {when.operator!r}")
            if not matches:
                continue
        if constraint.kind != "any-of":
            _schema_error(f"unsupported constraint kind {constraint.kind!r}")
        if not any(
            path in present or values.get(path) not in (None, "")
            for path in constraint.paths
        ):
            errors[constraint.error_path] = constraint.message
    return errors


@dataclass(frozen=True)
class CategoryUI:
    id: str
    label: str
    title: str
    description: str
    selection: Literal["none", "single", "multiple", "ordered"]
    default: str | tuple[str, ...] | None = None
    order: int = 0
    config_path: str | None = None


@dataclass(frozen=True)
class SchemaUI:
    categories: tuple[CategoryUI, ...]


@dataclass(frozen=True)
class ConfigField:
    key: str
    value_type: type
    description: str
    default: Any = _MISSING
    cli_flag: str | None = None
    choices: Mapping[Any, str] | None = None
    minimum: int | None = None
    maximum: int | None = None
    validator: Callable[[Any], None] | None = None
    c_projection: CProjection | None = None
    secret: bool = False
    ui: FieldUI = field(default_factory=FieldUI)

    @property
    def required(self) -> bool:
        return self.default is _MISSING

    def validate(self, value: Any) -> Any:
        if self.value_type is bool:
            if not isinstance(value, bool):
                raise ValueError("must be a boolean")
        elif self.value_type is int:
            if not isinstance(value, int) or isinstance(value, bool):
                raise ValueError("must be an integer")
        elif self.value_type is str:
            if not isinstance(value, str):
                raise ValueError("must be a string")
        elif self.value_type is Path:
            if not isinstance(value, (str, Path)):
                raise ValueError("must be a path string")
            value = Path(value)
        elif self.value_type is tuple:
            if not isinstance(value, (list, tuple)):
                raise ValueError("must be an array")
            value = tuple(value)
        elif not isinstance(value, self.value_type):
            raise ValueError(f"must be {self.value_type.__name__}")

        if self.choices is not None:
            try:
                valid_choice = value in self.choices
            except TypeError:
                valid_choice = False
            if not valid_choice:
                valid = ", ".join(repr(choice) for choice in self.choices)
                raise ValueError(f"must be one of {valid}")
        if self.minimum is not None and value < self.minimum:
            raise ValueError(f"must be at least {self.minimum}")
        if self.maximum is not None and value > self.maximum:
            raise ValueError(f"must be at most {self.maximum}")
        if self.validator is not None:
            self.validator(value)
        return value


@dataclass(frozen=True)
class ConfigSchema:
    fields: tuple[ConfigField, ...] = ()
    constraints: tuple[ConfigConstraint, ...] = ()
    ui: SchemaUI | None = None

    @classmethod
    def combine(cls, owned: list[tuple[str, "ConfigSchema"]]) -> "ConfigSchema":
        fields: list[ConfigField] = []
        constraints: list[ConfigConstraint] = []
        schema_ui: SchemaUI | None = None
        keys: dict[str, str] = {}
        flags: dict[str, str] = {}
        macros: dict[str, str] = {}
        for owner, schema in owned:
            if schema.ui is not None:
                if schema_ui is not None and schema.ui != schema_ui:
                    _schema_error("combined schemas declare conflicting UI metadata")
                schema_ui = schema.ui
            for config_field in schema.fields:
                if config_field.key in keys:
                    _schema_error(
                        f"config key {config_field.key!r} is owned by both {keys[config_field.key]} and {owner}"
                    )
                keys[config_field.key] = owner
                if config_field.cli_flag:
                    if config_field.cli_flag in flags:
                        _schema_error(
                            f"CLI flag --{config_field.cli_flag} is owned by both "
                            f"{flags[config_field.cli_flag]} and {owner}"
                        )
                    flags[config_field.cli_flag] = owner
                projection = config_field.c_projection
                if projection:
                    for name in projection.names():
                        if name.startswith("VELES_PLUGIN_"):
                            _schema_error(
                                f"C macro {name!r} uses the reserved plugin-selection prefix"
                            )
                        if name in macros:
                            _schema_error(
                                f"C macro {name!r} is owned by both {macros[name]} and {owner}"
                            )
                        macros[name] = owner
                fields.append(config_field)
            constraints.extend(schema.constraints)
        return cls(tuple(fields), tuple(constraints), schema_ui)


def _schema_error(message: str) -> None:
    raise VelesError(f"invalid configuration schema: {message}")


ConfigSource = Literal["default", "toml", "cli"]


@dataclass(frozen=True)
class ResolvedConfig:
    values: Mapping[str, Any]
    sources: Mapping[str, ConfigSource]
    schema: ConfigSchema

    def get(
        self, key: str, expected_type: type | None = None, default: Any = None
    ) -> Any:
        value = self.values.get(key, default)
        if (
            expected_type is not None
            and value is not None
            and not isinstance(value, expected_type)
        ):
            raise TypeError(f"config value {key!r} is not {expected_type.__name__}")
        return value

    def require(self, key: str, expected_type: type | None = None) -> Any:
        if key not in self.values:
            raise KeyError(key)
        return self.get(key, expected_type)

    def c_defines(self) -> tuple[CDefine, ...]:
        result: list[CDefine] = []
        for config_field in self.schema.fields:
            if (
                config_field.c_projection is None
                or config_field.key not in self.values
                or self.values[config_field.key] is None
            ):
                continue
            result.extend(
                config_field.c_projection.defines(self.values[config_field.key])
            )
        return tuple(result)
