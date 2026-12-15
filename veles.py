#!/usr/bin/env python3
from __future__ import annotations

import sys

from buildtools import MIN_PYTHON_VERSION

if sys.version_info < MIN_PYTHON_VERSION:
    required = ".".join(map(str, MIN_PYTHON_VERSION))
    sys.exit(f"error: Python {required}+ is required")

# Delay imports that require tomllib until the version check has succeeded.
from buildtools.commands import COMMANDS, DEFAULT_COMMAND  # noqa: E402
from buildtools.errors import VelesError  # noqa: E402


def _print_global_help() -> None:
    usage = "|".join(COMMANDS)
    print(f"usage: veles.py [{usage}] [options]")
    print("")
    print("commands:")
    for command in COMMANDS.values():
        suffix = " (default)" if command.default else ""
        print(f"  {command.name:<8} {command.help}{suffix}")
    print("")
    print("Use 'python veles.py build --help' for build options.")


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] in {"-h", "--help"}:
        _print_global_help()
        return 0
    if argv and argv[0] in COMMANDS:
        command_name = argv.pop(0)
    else:
        command_name = DEFAULT_COMMAND
    try:
        return COMMANDS[command_name].run(argv)
    except VelesError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return exc.exit_code


if __name__ == "__main__":
    sys.exit(main())
