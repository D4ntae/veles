from __future__ import annotations

from pathlib import Path

from buildtools import ROOT


def display_path(path: Path) -> Path:
    try:
        return path.relative_to(ROOT)
    except ValueError:
        return path


def write_text_if_changed(
    path: Path,
    content: str,
    verbosity: int = 0,
) -> bool:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and path.read_text() == content:
        return False
    path.write_text(content)
    if verbosity >= 1:
        print(f"wrote {display_path(path)}")
    return True
