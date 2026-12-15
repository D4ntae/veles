from __future__ import annotations

import shutil
from pathlib import Path

from buildtools import CACHE_DIR, DIST_DIR, ROOT


OWNERSHIP_MARKER = ".veles-build-directory"
_OWNERSHIP_CONTENT = "Veles build output directory v1\n"


def ownership_marker(path: Path) -> Path:
    """Keep ownership metadata beside output directories, never in downloads."""
    return path.parent / f".{path.name}{OWNERSHIP_MARKER}"


def resolve_build_dir(path: Path) -> Path:
    """Resolve an output path without silently following directory symlinks."""
    requested = path.expanduser()
    if not requested.is_absolute():
        requested = ROOT / requested
    for component in (requested, *requested.parents):
        if component.is_symlink():
            raise ValueError(
                f"refusing symbolic-link output directory component: {component}"
            )
    return requested.resolve()


def validate_build_directory(path: Path) -> Path:
    """Allow conventional output directories or explicitly owned custom ones.

    Empty/missing custom directories can be claimed when writing starts. Never
    adopt a populated directory implicitly, even when explicitly passed by CLI.
    """
    build_dir = resolve_build_dir(path)
    root = ROOT.resolve()
    if (
        build_dir == root
        or build_dir in root.parents
        or build_dir == Path.home().resolve()
    ):
        raise ValueError(f"refusing to clean protected directory: {build_dir}")
    if build_dir.exists() and not build_dir.is_dir():
        raise ValueError(f"output path is not a directory: {build_dir}")
    conventional = any(
        build_dir.is_relative_to(directory.resolve())
        for directory in (CACHE_DIR, DIST_DIR)
    )
    marker = ownership_marker(build_dir)
    if marker.is_symlink() or (
        marker.exists()
        and (
            not marker.is_file()
            or marker.read_text(encoding="utf-8") != _OWNERSHIP_CONTENT
        )
    ):
        raise ValueError(f"invalid output directory ownership marker: {marker}")
    if (
        not conventional
        and build_dir.exists()
        and any(build_dir.iterdir())
        and not marker.is_file()
    ):
        raise ValueError(
            f"refusing unowned non-empty output directory: {build_dir}; "
            "select an empty directory or a directory previously created by Veles"
        )
    return build_dir


def prepare_build_directory(path: Path) -> Path:
    build_dir = validate_build_directory(path)
    build_dir.mkdir(parents=True, exist_ok=True)
    marker = ownership_marker(build_dir)
    if not marker.exists():
        with marker.open("x", encoding="utf-8") as output:
            output.write(_OWNERSHIP_CONTENT)
    return build_dir


def clean_build_directory(path: Path) -> bool:
    """Remove a validated, build-owned directory; reject ambiguous ownership."""
    build_dir = validate_build_directory(path)
    removed = build_dir.exists()
    if removed:
        shutil.rmtree(build_dir)
    ownership_marker(build_dir).unlink(missing_ok=True)
    return removed
