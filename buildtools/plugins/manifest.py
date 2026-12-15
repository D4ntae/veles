from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import tomllib

from buildtools.errors import VelesError


@dataclass(frozen=True)
class PluginManifest:
    name: str
    description: str


def load_manifest(plugin_dir: Path) -> PluginManifest:
    path = plugin_dir / "plugin.toml"
    if not path.is_file():
        raise VelesError(f"plugin manifest not found: {path}")
    try:
        with path.open("rb") as manifest_file:
            data = tomllib.load(manifest_file)
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise VelesError(f"failed to parse plugin manifest {path}: {exc}") from exc

    unknown_sections = sorted(set(data) - {"plugin"})
    if unknown_sections:
        raise VelesError(
            f"plugin manifest {path} has unknown section(s): "
            f"{', '.join(unknown_sections)}"
        )
    if not isinstance(data.get("plugin"), dict):
        raise VelesError(f"plugin manifest {path} requires [plugin]")
    plugin = data["plugin"]
    unknown = sorted(set(plugin) - {"name", "description"})
    if unknown:
        raise VelesError(
            f"plugin manifest {path} has unknown field(s): {', '.join(unknown)}"
        )

    name = plugin.get("name", plugin_dir.name.replace("_", " ").title())
    if not isinstance(name, str) or not name:
        raise VelesError(f"plugin manifest {path} [plugin].name must be a string")
    description = plugin.get("description")
    if not isinstance(description, str) or not description:
        raise VelesError(
            f"plugin manifest {path} [plugin].description must be a non-empty string"
        )
    return PluginManifest(name, description)
