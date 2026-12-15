import pytest

from build_options import CORE_SCHEMA
from buildtools.config import resolve_config
from buildtools.errors import VelesError
from buildtools.schema import (
    CategoryUI,
    Condition,
    ConfigConstraint,
    ConfigField,
    ConfigSchema,
    FieldUI,
    SchemaUI,
    constraint_errors,
)


@pytest.mark.parametrize(
    "kind,value",
    [(bool, 1), (bool, "true"), (int, True), (int, 1.5), (str, 1), (tuple, "a,b")],
)
def test_strict_types(kind, value):
    with pytest.raises(ValueError):
        ConfigField("example.value", kind, "Value").validate(value)


def test_core_fields_are_placed_in_build_and_payload_sections():
    sections = {field.key: field.ui.section for field in CORE_SCHEMA.fields}

    assert sections["payload.format"] == "delivery"
    assert all(
        section == "build"
        for key, section in sections.items()
        if key != "payload.format"
    )


@pytest.mark.parametrize("value", [0, 10])
def test_integer_bounds_are_inclusive(value):
    field = ConfigField("example.value", int, "Value", minimum=0, maximum=10)
    assert field.validate(value) == value


def test_choices_are_enforced():
    field = ConfigField(
        "example.mode", str, "Mode", choices={"one": "First", "two": "Second"}
    )
    assert field.validate("one") == "one"
    with pytest.raises(ValueError, match="must be one of"):
        field.validate("other")


def test_custom_validator_runs():
    def nonempty(value):
        if not value:
            raise ValueError("must not be empty")

    field = ConfigField("example.name", str, "Name", validator=nonempty)
    assert field.validate("demo") == "demo"
    with pytest.raises(ValueError, match="must not be empty"):
        field.validate("")


@pytest.mark.parametrize("collision", ["key", "flag"])
def test_combined_schema_rejects_duplicate_ownership(collision):
    first = ConfigSchema((ConfigField("example.first", str, "First", cli_flag="name"),))
    second = ConfigSchema(
        (
            ConfigField(
                "example.first" if collision == "key" else "example.second",
                str,
                "Second",
                cli_flag="name",
            ),
        )
    )
    with pytest.raises(VelesError) as error:
        ConfigSchema.combine([("first-owner", first), ("second-owner", second)])
    assert "first-owner" in str(error.value)
    assert "second-owner" in str(error.value)


def test_combination_preserves_order_and_constraints():
    rule = ConfigConstraint(
        "any-of", ("example.first",), "Provide first", "example.first"
    )
    first = ConfigSchema(
        (ConfigField("example.first", str, "First"),), constraints=(rule,)
    )
    second = ConfigSchema((ConfigField("example.second", str, "Second"),))
    combined = ConfigSchema.combine([("first", first), ("second", second)])
    assert [field.key for field in combined.fields] == [
        "example.first",
        "example.second",
    ]
    assert combined.constraints == (rule,)


def test_conflicting_ui_metadata_is_rejected():
    first = SchemaUI((CategoryUI("one", "One", "One", "", "single"),))
    second = SchemaUI((CategoryUI("two", "Two", "Two", "", "single"),))
    with pytest.raises(VelesError, match="conflicting UI metadata"):
        ConfigSchema.combine(
            [("first", ConfigSchema(ui=first)), ("second", ConfigSchema(ui=second))]
        )


@pytest.mark.parametrize(
    "values,present,expected",
    [
        ({}, None, {"example.input": "Provide an input"}),
        ({"example.file": ""}, None, {"example.input": "Provide an input"}),
        ({"example.file": None}, None, {"example.input": "Provide an input"}),
        ({"example.file": "input.txt"}, None, {}),
        ({"example.text": "text"}, None, {}),
        ({}, {"example.file"}, {}),
    ],
)
def test_any_of_constraint(values, present, expected):
    rule = ConfigConstraint(
        "any-of", ("example.file", "example.text"), "Provide an input", "example.input"
    )
    assert constraint_errors((rule,), values, present) == expected


@pytest.mark.parametrize(
    "operator,mode,applies",
    [
        ("equals", "manual", True),
        ("equals", "automatic", False),
        ("not-equals", "manual", False),
        ("not-equals", "automatic", True),
    ],
)
def test_conditional_constraints(operator, mode, applies):
    rule = ConfigConstraint(
        "any-of",
        ("example.input",),
        "Required",
        "example.input",
        Condition("example.mode", operator, "manual"),
    )
    assert bool(constraint_errors((rule,), {"example.mode": mode})) is applies


def test_ui_visibility_does_not_disable_validation():
    schema = ConfigSchema(
        (
            ConfigField(
                "example.count",
                int,
                "Count",
                ui=FieldUI(visible_when=Condition("example.mode", "equals", "manual")),
            ),
        )
    )
    with pytest.raises(VelesError, match="must be an integer"):
        resolve_config({"example": {"count": "wrong"}}, schema, {})


def test_resolution_enforces_constraints():
    rule = ConfigConstraint(
        "any-of", ("example.input",), "Provide an input", "example.input"
    )
    schema = ConfigSchema(
        (ConfigField("example.input", str, "Input", default=""),), constraints=(rule,)
    )
    with pytest.raises(VelesError, match="Provide an input"):
        resolve_config({}, schema, {})
    assert (
        resolve_config({}, schema, {"example.input": "text"}).require("example.input")
        == "text"
    )
