from pathlib import Path

import pytest

from build_options import CORE_SCHEMA
from buildtools.config import (
    load_toml,
    print_config,
    resolve_config,
    validate_bootstrap,
)
from buildtools.errors import VelesError
from buildtools.plugins.registry import PluginRegistry
from buildtools.schema import ConfigField, ConfigSchema


@pytest.fixture
def schema():
    return ConfigSchema(
        fields=(
            ConfigField(
                "example.count",
                int,
                "Example count",
                default=2,
                cli_flag="count",
                minimum=0,
                maximum=10,
            ),
            ConfigField("example.enabled", bool, "Enable example", default=True),
            ConfigField("example.path", Path, "Example path", default=None),
            ConfigField("example.names", tuple, "Example names", default=()),
        )
    )


@pytest.mark.parametrize(
    "toml,cli,expected,source",
    [
        ({}, {}, 2, "default"),
        ({"example": {"count": 3}}, {}, 3, "toml"),
        ({"example": {"count": 3}}, {"example.count": 4}, 4, "cli"),
        ({"example": {"count": 3}}, {"example.count": None}, 3, "toml"),
        ({"example": {"count": 3}}, {"example.count": 0}, 0, "cli"),
    ],
)
def test_precedence_and_provenance(schema, toml, cli, expected, source):
    config = resolve_config(toml, schema, cli)
    assert config.require("example.count", int) == expected
    assert config.sources["example.count"] == source


def payload_schema() -> ConfigSchema:
    return ConfigSchema.combine(
        [
            ("core", CORE_SCHEMA),
            (
                "delivery.resource",
                ConfigSchema((ConfigField("payload.path", Path, "Payload path"),)),
            ),
        ]
    )


@pytest.mark.parametrize(
    "filename,expected",
    [
        ("payload.exe", "exe"),
        ("payload.DLL", "dll"),
        ("payload.bin", "shellcode"),
        ("payload.raw", "shellcode"),
    ],
)
def test_payload_format_is_detected_from_known_extensions(filename, expected):
    config = resolve_config({"payload": {"path": filename}}, payload_schema(), {})
    assert config.require("payload.format", str) == expected
    assert config.sources["payload.format"] == "toml"


def test_cli_payload_path_drives_format_detection():
    config = resolve_config({}, payload_schema(), {"payload.path": Path("payload.dll")})
    assert config.require("payload.format", str) == "dll"
    assert config.sources["payload.format"] == "cli"


def test_unknown_payload_extension_requires_manual_format():
    with pytest.raises(VelesError, match="payload.format must be specified manually"):
        resolve_config({"payload": {"path": "payload.dat"}}, payload_schema(), {})

    config = resolve_config(
        {"payload": {"path": "payload.dat", "format": "shellcode"}},
        payload_schema(),
        {},
    )
    assert config.require("payload.format", str) == "shellcode"


def test_known_payload_extension_rejects_conflicting_manual_format():
    with pytest.raises(VelesError, match="payload.format must be 'exe'"):
        resolve_config(
            {"payload": {"path": "payload.exe", "format": "dll"}},
            payload_schema(),
            {},
        )


def test_false_cli_override_is_not_ignored(schema):
    config = resolve_config({}, schema, {"example.enabled": False})
    assert config.require("example.enabled", bool) is False
    assert config.sources["example.enabled"] == "cli"


def test_values_are_normalized_without_mutating_inputs(schema):
    names = ["one", "two"]
    config = resolve_config(
        {"example": {"path": "relative/file", "names": names}}, schema, {}
    )
    assert config.require("example.path", Path) == Path("relative/file")
    assert config.require("example.names", tuple) == ("one", "two")
    names.append("three")
    assert config.require("example.names") == ("one", "two")
    with pytest.raises(TypeError):
        config.values["example.count"] = 9
    with pytest.raises(TypeError):
        config.sources["example.count"] = "cli"


@pytest.mark.parametrize(
    "data,fragment",
    [
        ({"example": {"cout": 1}}, "did you mean 'example.count'"),
        ({"unknown": {}}, "unknown"),
        ({"example": {"unknown": {}}}, "example.unknown"),
        ({"example": {"count": True}}, "must be an integer"),
        ({"example": {"count": -1}}, "at least 0"),
        ({"example": {"count": 11}}, "at most 10"),
    ],
)
def test_invalid_toml_reports_actionable_error(schema, data, fragment):
    with pytest.raises(VelesError) as error:
        resolve_config(data, schema, {})
    assert fragment in str(error.value)


def test_pipeline_plugins_are_selected_under_plugins():
    profile = {
        "plugins": {
            "arsenal": [],
            "pipeline": ["aes", "zlib"],
            "delivery": "resource",
            "processor": "pe",
            "injection": "thread",
            "output": "raw",
        }
    }
    validate_bootstrap(profile)


def test_registry_reads_pipeline_plugins_from_plugins_table():
    profile = {
        "plugins": {
            "arsenal": ["etw"],
            "pipeline": ["aes", "zlib"],
            "delivery": "resource",
            "processor": "pe",
            "injection": "thread",
            "output": "raw",
        }
    }
    assert PluginRegistry._selected_plugin_ids(profile) == [
        ("arsenal", "etw"),
        ("pipeline", "aes"),
        ("pipeline", "zlib"),
        ("delivery", "resource"),
        ("processor", "pe"),
        ("injection", "thread"),
        ("output", "raw"),
    ]


def test_invalid_pipeline_plugin_selection_is_actionable():
    profile = {
        "plugins": {
            "arsenal": [],
            "pipeline": "aes",
            "delivery": "resource",
            "processor": "pe",
            "injection": "thread",
            "output": "raw",
        }
    }
    with pytest.raises(
        VelesError, match=r"\[plugins\]\.pipeline must be an array of strings"
    ):
        validate_bootstrap(profile)


def test_invalid_cli_value_identifies_flag(schema):
    with pytest.raises(VelesError, match="--count: must be an integer"):
        resolve_config({}, schema, {"example.count": "three"})


def test_required_value_is_not_optional():
    schema = ConfigSchema((ConfigField("example.name", str, "Name"),))
    with pytest.raises(
        VelesError, match="required configuration value is missing: example.name"
    ):
        resolve_config({}, schema, {})
    assert (
        resolve_config({"example": {"name": "demo"}}, schema, {}).require(
            "example.name"
        )
        == "demo"
    )


def test_invalid_default_reports_schema_field():
    schema = ConfigSchema((ConfigField("example.count", int, "Count", default="bad"),))
    with pytest.raises(VelesError, match="invalid default for example.count"):
        resolve_config({}, schema, {})


def test_optional_none_default_remains_unset(schema):
    config = resolve_config({}, schema, {})
    assert config.require("example.path") is None


@pytest.mark.parametrize("color", [False, True])
def test_print_config_redacts_secrets(capsys, color):
    secret = "test-secret-must-never-be-printed"
    schema = ConfigSchema(
        (ConfigField("example.token", str, "Access token", secret=True),)
    )
    config = resolve_config({"example": {"token": secret}}, schema, {})
    print_config(config, color=color)
    output = capsys.readouterr().out
    assert secret not in output
    assert "(set)" in output
    assert "example.token" in output
    if not color:
        assert "\x1b[" not in output


def test_load_toml(tmp_path):
    path = tmp_path / "example.toml"
    path.write_text("[example]\ncount = 3\n", encoding="utf-8")
    assert load_toml(path) == {"example": {"count": 3}}


@pytest.mark.parametrize("kind", ["missing", "invalid", "directory"])
def test_load_errors_are_user_facing(tmp_path, kind):
    path = tmp_path / "example.toml"
    if kind == "invalid":
        path.write_text("[broken", encoding="utf-8")
    elif kind == "directory":
        path.mkdir()
    with pytest.raises(VelesError) as error:
        load_toml(path)
    assert str(path) in str(error.value)
