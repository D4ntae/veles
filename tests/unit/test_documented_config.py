"""Contracts from configuration/index.md, validation.md, and cli/index.md."""

import pytest

from buildtools.config import print_config, resolve_config
from buildtools.errors import VelesError
from buildtools.schema import ConfigField, ConfigSchema, IntDefine


def test_required_field_can_be_supplied_only_by_cli(capsys):
    """configuration/index.md: required values may come from TOML or CLI."""
    schema = ConfigSchema((ConfigField("example.name", str, "Name", cli_flag="name"),))
    config = resolve_config({}, schema, {"example.name": "from-cli"})
    assert config.require("example.name") == "from-cli"
    print_config(config, color=False)
    output = capsys.readouterr().out
    assert "from-cli" in output
    assert "source : cli" in output


@pytest.mark.parametrize("unknown", [{"unused": {"enabled": True}}, {"unused": {}}])
def test_unselected_schema_configuration_is_rejected(unknown):
    """configuration/build-toml.md: absent package schemas do not allow fields."""
    schema = ConfigSchema(
        (ConfigField("selected.enabled", bool, "Enabled", default=False),)
    )
    with pytest.raises(VelesError, match="unknown configuration option"):
        resolve_config(unknown, schema, {})


def test_combined_schema_rejects_duplicate_c_macro_owners():
    """creating-plugins/manifest.md: schemas must not collide on C macro names."""
    schemas = [
        (
            owner,
            ConfigSchema(
                (
                    ConfigField(
                        f"{owner}.limit",
                        int,
                        "Limit",
                        c_projection=IntDefine("EXAMPLE_LIMIT"),
                    ),
                )
            ),
        )
        for owner in ("first", "second")
    ]
    with pytest.raises(
        VelesError, match="C macro 'EXAMPLE_LIMIT' is owned by both first and second"
    ):
        ConfigSchema.combine(schemas)


def test_reserved_presence_macro_prefix_is_rejected():
    """creating-plugins/manifest.md: VELES_PLUGIN_ is reserved."""
    schema = ConfigSchema(
        (
            ConfigField(
                "example.limit",
                int,
                "Limit",
                c_projection=IntDefine("VELES_PLUGIN_EXAMPLE"),
            ),
        )
    )
    with pytest.raises(VelesError, match="reserved plugin-selection prefix"):
        ConfigSchema.combine([("example", schema)])


@pytest.mark.parametrize("value_type,value", [(int, 0), (bool, False)])
def test_all_populated_secret_values_are_redacted(capsys, value_type, value):
    """cli/index.md: secrets are displayed only as '(set)' (not their value)."""
    schema = ConfigSchema(
        (ConfigField("example.secret", value_type, "Secret", secret=True),)
    )
    config = resolve_config({"example": {"secret": value}}, schema, {})
    print_config(config, color=False)
    output = capsys.readouterr().out
    assert "value  : (set)" in output
    assert f"value  : {value}" not in output


@pytest.mark.parametrize("value", [None, ""])
def test_unset_secrets_remain_not_set(capsys, value):
    schema = ConfigSchema(
        (ConfigField("example.secret", str, "Secret", default=value, secret=True),)
    )
    print_config(resolve_config({}, schema, {}), color=False)
    output = capsys.readouterr().out
    assert "value  : (not set)" in output
    assert "value  : (set)" not in output
