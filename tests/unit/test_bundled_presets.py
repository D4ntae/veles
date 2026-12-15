from pathlib import Path

from build_options import CORE_SCHEMA
from buildtools import ROOT
from buildtools.config import load_toml, resolve_config, validate_bootstrap
from buildtools.plugins import PluginCatalog
from buildtools.plugins.registry import PluginRegistry


def test_bundled_presets_resolve_against_the_current_plugin_catalog(tmp_path):
    presets = sorted((ROOT / "deployment" / "presets").glob("*.toml"))
    assert presets, "at least one bundled preset must ship"

    for preset in presets:
        profile = load_toml(preset)
        validate_bootstrap(profile)
        registry = PluginRegistry.select(profile, PluginCatalog.discover())
        schema = registry.combined_schema(CORE_SCHEMA)
        payload_format = profile.get("payload", {}).get("format")
        fixture_suffix = {
            "exe": ".exe",
            "dll": ".dll",
            "shellcode": ".bin",
        }.get(payload_format, ".bin")
        overrides = {
            field.key: Path(f"fixture{fixture_suffix}")
            for field in schema.fields
            if field.ui.format == "payload-upload"
        }
        config = resolve_config(profile, schema, overrides)
        registry.configure(config, tmp_path / preset.stem)
