from __future__ import annotations

import shutil
import tempfile
import warnings
from pathlib import Path
from typing import Iterable

from buildtools.clean import (
    prepare_build_directory,
    validate_build_directory,
)


def publish_files(
    directory: Path, publications: Iterable[tuple[Path, Path]]
) -> tuple[Path, ...]:
    """Stage a complete replacement, retaining previous files on failure.

    The two directory renames are not a concurrent-reader transaction. Callers
    must serialize publication to a given directory.
    """
    target = validate_build_directory(directory)
    files = tuple(publications)
    destinations: set[Path] = set()
    for source, relative in files:
        if relative.is_absolute() or not relative.parts or ".." in relative.parts:
            raise ValueError(f"invalid publication destination: {relative}")
        if any(
            relative.is_relative_to(previous) or previous.is_relative_to(relative)
            for previous in destinations
        ):
            raise ValueError(f"conflicting publication destination: {relative}")
        destinations.add(relative)
        resolved_source = source.resolve()
        if not resolved_source.is_file():
            raise ValueError(f"published source file does not exist: {source}")
        if resolved_source.is_relative_to(target):
            raise ValueError(
                f"published source file is inside output directory: {source}"
            )

    # Claim the target without removing any existing files. The marker lives
    # beside it, so ownership metadata cannot become a published artifact.
    prepare_build_directory(target)
    workspace = Path(
        tempfile.mkdtemp(prefix=f".{target.name}-publish-", dir=target.parent)
    )
    staged = workspace / "replacement"
    backup = workspace / "previous"
    committed = False
    try:
        staged.mkdir()
        for source, relative in files:
            destination = staged / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, destination)
        validate_build_directory(target)
        if target.exists():
            target.rename(backup)
        try:
            staged.rename(target)
        except OSError:
            if backup.exists():
                try:
                    backup.rename(target)
                except OSError as exc:
                    raise OSError(
                        f"publication rollback failed; previous files preserved at {backup}"
                    ) from exc
            raise
        committed = True
    finally:
        # A failed rollback must never cause the only remaining copy to be removed.
        if committed or not backup.exists():
            try:
                shutil.rmtree(workspace)
            except OSError as exc:
                warnings.warn(
                    f"could not remove publication workspace {workspace}: {exc}"
                )
    return tuple(target / relative for _, relative in files)
