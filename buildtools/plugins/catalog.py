from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import Mapping

from buildtools import ROOT
from buildtools.errors import VelesError
from buildtools.plugins.manifest import PluginManifest, load_manifest

PLUGIN_CATEGORIES = (
    "arsenal",
    "delivery",
    "pipeline",
    "processor",
    "injection",
    "output",
)


@dataclass(frozen=True)
class CatalogPlugin:
    path: Path
    manifest: PluginManifest

    @property
    def plugin_id(self) -> str:
        return f"{self.category}.{self.path.name}"

    @property
    def category(self) -> str:
        return self.path.parent.name

    @property
    def name(self) -> str:
        return self.manifest.name

    @property
    def description(self) -> str:
        return self.manifest.description

    @property
    def sources(self) -> tuple[Path, ...]:
        source_dir = self.path / "src"
        return tuple(sorted(source_dir.rglob("*.c"))) if source_dir.is_dir() else ()

    @property
    def include_dirs(self) -> tuple[Path, ...]:
        include_dir = self.path / "include"
        return (include_dir,) if include_dir.is_dir() else ()


def load_catalog_plugin(plugin_dir: Path) -> CatalogPlugin:
    plugin_dir = plugin_dir.resolve()
    manifest = load_manifest(plugin_dir)
    package = CatalogPlugin(plugin_dir, manifest)
    if package.category not in PLUGIN_CATEGORIES:
        choices = ", ".join(PLUGIN_CATEGORIES)
        raise VelesError(
            f"plugin {package.plugin_id} has unsupported category "
            f"{package.category!r}; expected one of: {choices}"
        )
    if not plugin_dir.name.isascii() or not plugin_dir.name.isidentifier():
        raise VelesError(f"plugin directory has an invalid name: {plugin_dir}")
    return package


class PluginCatalog:
    """Validated metadata for plugins bundled in this repository."""

    def __init__(self, plugins: Mapping[str, CatalogPlugin]):
        self.plugins = MappingProxyType(dict(plugins))

    @classmethod
    def discover(cls) -> "PluginCatalog":
        plugins: dict[str, CatalogPlugin] = {}
        for manifest_path in sorted((ROOT / "plugins").glob("*/*/plugin.toml")):
            package = load_catalog_plugin(manifest_path.parent)
            if package.plugin_id in plugins:
                raise VelesError(f"duplicate bundled plugin id {package.plugin_id!r}")
            plugins[package.plugin_id] = package
        return cls(plugins)

    def require(self, plugin_id: str) -> CatalogPlugin:
        plugin = self.plugins.get(plugin_id)
        if plugin is not None:
            return plugin
        choices = ", ".join(sorted(self.plugins))
        raise VelesError(
            f"unknown bundled plugin {plugin_id!r}; available plugins: {choices}"
        )
