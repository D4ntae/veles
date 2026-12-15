from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

_SAFE_COMPONENT = re.compile(r"[^A-Za-z0-9_.-]+")


@dataclass(frozen=True)
class BuildGraph:
    sources: tuple[Path, ...]
    plugin_sources: tuple[tuple[str, Path, Path], ...]
    include_dirs: tuple[Path, ...]
    libraries: tuple[str, ...] = ()


def _object_path(
    plugin_id: str,
    plugin_dir: Path,
    source: Path,
    index: int,
    build_dir: Path,
) -> Path:
    safe_id = _SAFE_COMPONENT.sub("_", plugin_id)
    try:
        relative = source.resolve().relative_to(plugin_dir.resolve())
        parts = list(relative.with_suffix("").parts)
    except ValueError:
        parts = [f"external_{index}", source.stem]
    safe_parts = [_SAFE_COMPONENT.sub("_", part) for part in parts]
    return (
        build_dir / "plugin-objects" / safe_id / Path(*safe_parts).with_suffix(".obj")
    )
