from __future__ import annotations

import argparse
import sys
from collections.abc import Mapping
from pathlib import Path

from buildtools import MIN_PYTHON_VERSION
from buildtools.build import prepare_build
from buildtools.commands.base import Command
from buildtools.console import colorize
from buildtools.tools import (
    LLVM_MAJOR,
    ToolInfo,
    check_xwin,
    python_dependency_status,
    resolve_required_tools,
)


def _state_color(state: str) -> str:
    if state == "ok":
        return "green"
    if state == "unknown":
        return "yellow"
    return "red"


def _print_title(title: str, color: bool) -> None:
    print(colorize(title, "blue", color))


def _print_state(state: str, detail: str, color: bool) -> None:
    marker = colorize(f"{state:<7}", _state_color(state), color)
    print(f"  {marker} {colorize(detail, 'white', color)}")


def print_doctor_status(
    tools: Mapping[str, ToolInfo],
    include_python: bool = True,
    color: bool = True,
) -> int:
    ok = True
    if include_python:
        py_ok = sys.version_info >= MIN_PYTHON_VERSION
        _print_title("Python", color)
        _print_state(
            "ok" if py_ok else "wrong",
            "python: "
            f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}",
            color,
        )
        ok = ok and py_ok
        for dep in python_dependency_status():
            _print_state(
                "ok" if dep["ok"] else "missing",
                f"python package: {dep['name']}",
                color,
            )
            ok = ok and dep["ok"]

    _print_title("Toolchain", color)
    for name, info in tools.items():
        if name in {"clang-cl", "clang", "opt", "lld-link", "llvm-ml", "llvm-rc"}:
            if info.ok:
                state = "ok"
            elif info.path is None:
                state = "missing"
            elif info.major is None:
                state = "unknown"
            else:
                state = "wrong"
            suffix = "" if info.ok else f" (expected LLVM {LLVM_MAJOR}.x)"
            _print_state(state, f"{name}: {info.version}{suffix}", color)
        else:
            state = "ok" if info.ok else "missing"
            detail = info.path or "missing"
            _print_state(state, f"{name}: {detail}", color)
        ok = ok and info.ok

    _print_title("xwin", color)
    for item in check_xwin():
        _print_state(
            "ok" if item["ok"] else "missing",
            str(item["path"]),
            color,
        )
        ok = ok and item["ok"]
    return 0 if ok else 1


def run(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="veles.py doctor",
        description="Check the base environment without loading a build configuration.",
        epilog="Pass --config PATH to also check configuration-specific prerequisites.",
    )
    parser.add_argument("--config", type=Path, metavar="PATH")
    parser.add_argument("--no-color", action="store_true")
    args, remaining = parser.parse_known_args(argv)
    if remaining and args.config is None:
        parser.error("configuration-specific options require --config PATH")
    color = not args.no_color
    _print_title("Base environment", color)
    status = print_doctor_status(resolve_required_tools([]), color=color)
    if args.config is not None:
        _print_title("Configured prerequisites", color)
        build = prepare_build(argv, "veles.py doctor")
        status = max(
            status,
            print_doctor_status(build.tools, include_python=False, color=color),
        )
    return status


COMMAND = Command("doctor", "check prerequisites and tool versions", run)
