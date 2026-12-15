from __future__ import annotations

import json

from buildtools import ROOT
from buildtools.generated import write_text_if_changed
from buildtools.native import NativeBuild


def write_compile_flags(native: NativeBuild, verbosity: int = 0) -> None:
    """Write the exact shared flags used by the native C compilation step."""

    content = "\n".join(native.editor_flags) + "\n"
    write_text_if_changed(ROOT / "compile_flags.txt", content, verbosity)


def write_compile_commands(native: NativeBuild, verbosity: int = 0) -> None:
    """Write exact source commands from the resolved native backend."""

    entries = [
        {
            "directory": str(native.root),
            "file": str(unit.source),
            "arguments": list(unit.editor_command),
        }
        for unit in native.compile_units
        if unit.editor_command is not None
    ]
    content = json.dumps(entries, indent=2) + "\n"
    write_text_if_changed(ROOT / "compile_commands.json", content, verbosity)
