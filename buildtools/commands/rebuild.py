from __future__ import annotations

from buildtools.build import prepare_build
from buildtools.commands.base import Command
from buildtools.commands.build import build_artifact


def run(argv: list[str]) -> int:
    build = prepare_build(argv, "veles.py rebuild", force_clean=True)
    return build_artifact(build)


COMMAND = Command("rebuild", "clean cache and rebuild the configured artifact", run)
