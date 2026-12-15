from __future__ import annotations

import argparse
import os
import shutil
import subprocess
from pathlib import Path

from buildtools import ROOT
from buildtools.commands.base import Command
from buildtools.errors import VelesError


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="veles.py format",
        description="Format tracked C, C++, and header files with clang-format.",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="check formatting without modifying files",
    )
    return parser


def _tracked_native_files() -> tuple[Path, ...]:
    result = subprocess.run(
        ["git", "ls-files", "-z", "--", "*.c", "*.cpp", "*.h"],
        cwd=ROOT,
        capture_output=True,
    )
    if result.returncode != 0:
        detail = result.stderr.decode(errors="replace").strip()
        suffix = f": {detail}" if detail else ""
        raise VelesError(f"could not list tracked native files{suffix}")
    files: list[Path] = []
    for value in result.stdout.split(b"\0"):
        if not value:
            continue
        path = ROOT / value.decode(errors="surrogateescape")
        if path.is_file():
            files.append(path)
    return tuple(files)


def run(argv: list[str]) -> int:
    args = _parser().parse_args(argv)
    configured = os.environ.get("CLANG_FORMAT", "clang-format")
    formatter = shutil.which(configured)
    if formatter is None:
        raise VelesError(f"clang-format executable not found: {configured}")

    files = _tracked_native_files()
    if not files:
        print("No tracked C, C++, or header files found.")
        return 0

    options = ("--dry-run", "--Werror") if args.check else ("-i",)
    result = subprocess.run(
        [formatter, *options, *(str(path) for path in files)],
        cwd=ROOT,
    )
    if result.returncode != 0:
        action = "check" if args.check else "formatting"
        raise VelesError(f"clang-format {action} failed", result.returncode)

    action = "Checked" if args.check else "Formatted"
    print(f"{action} {len(files)} tracked C, C++, and header files.")
    return 0


COMMAND = Command("format", "format or check native source files", run)
