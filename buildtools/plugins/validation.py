from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from build_options import CORE_SCHEMA
from buildtools import ROOT
from buildtools.errors import VelesError
from buildtools.plugins.catalog import CatalogPlugin, PluginCatalog
from buildtools.plugins.registry import load_builtin_plugin
from buildtools.schema import ConfigSchema


@dataclass(frozen=True)
class ValidationCheck:
    name: str
    detail: str = ""


@dataclass(frozen=True)
class PluginValidation:
    plugin_id: str
    checks: tuple[ValidationCheck, ...]


def validate_package(package: CatalogPlugin) -> PluginValidation:
    checks = [
        ValidationCheck("manifest", str(package.path / "plugin.toml")),
        ValidationCheck("native paths", "conventional sources and includes discovered"),
    ]
    module_path = package.path / "plugin.py"
    if (
        package.category in {"pipeline", "processor", "output"}
        and not module_path.is_file()
    ):
        raise VelesError(
            f"{package.category} plugin {package.plugin_id} requires plugin.py"
        )
    try:
        plugin = load_builtin_plugin(package)
    except VelesError:
        raise
    except Exception as exc:
        raise VelesError(
            f"plugin {package.plugin_id} module import failed: {exc}"
        ) from exc

    checks.append(
        ValidationCheck(
            "Python module",
            str(module_path) if module_path.is_file() else "manifest-only",
        )
    )
    try:
        schema = plugin.schema()
    except VelesError as exc:
        raise VelesError(f"plugin {package.plugin_id} schema failed: {exc}") from exc
    except Exception as exc:
        raise VelesError(
            f"plugin {package.plugin_id} schema raised an exception: {exc}"
        ) from exc
    if not isinstance(schema, ConfigSchema):
        raise VelesError(
            f"plugin {package.plugin_id} schema() must return ConfigSchema"
        )
    ConfigSchema.combine([("core", CORE_SCHEMA), (package.plugin_id, schema)])
    checks.append(
        ValidationCheck("configuration schema", f"{len(schema.fields)} fields")
    )

    checks.append(
        ValidationCheck(
            "category contract",
            "full plan requires --config"
            if package.category in {"pipeline", "processor", "output"}
            else package.category,
        )
    )
    return PluginValidation(package.plugin_id, tuple(checks))


def validate_plugin_id(
    plugin_id: str, catalog: PluginCatalog | None = None
) -> PluginValidation:
    selected_catalog = catalog or PluginCatalog.discover()
    return validate_package(selected_catalog.require(plugin_id))


def validate_with_config(plugin_id: str, config_path: Path) -> PluginValidation:
    from buildtools.build import prepare_build

    path = config_path if config_path.is_absolute() else ROOT / config_path
    build = prepare_build(
        ["--config", str(path.resolve()), "--no-color"],
        "veles.py plugin validate",
    )
    if plugin_id not in build.registry.selected_ids():
        raise VelesError(
            f"plugin {plugin_id!r} is not selected by configuration {path.resolve()}"
        )
    package_validation = validate_plugin_id(plugin_id)
    checks = (
        *package_validation.checks,
        ValidationCheck("resolved configuration", str(path.resolve())),
        ValidationCheck("plugin plan", "configured and normalized"),
        ValidationCheck("native plan", f"{len(build.graph.sources)} C sources"),
    )
    return PluginValidation(plugin_id, checks)
