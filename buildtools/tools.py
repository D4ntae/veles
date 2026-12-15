from __future__ import annotations

import os
import re
import shutil
import subprocess
from dataclasses import dataclass, replace
from pathlib import Path

LLVM_MAJOR = 22

LLVM_BASE_TOOLS = ["clang-cl", "lld-link", "llvm-ml", "llvm-rc"]
LLVM_PASS_TOOLS = ["clang", "opt"]
PRESENCE_TOOLS = ["make"]
XWIN_REQUIRED_PATHS = [
    "crt/include",
    "sdk/include/um",
    "sdk/include/shared",
    "sdk/include/ucrt",
    "crt/lib/x86_64",
    "sdk/lib/um/x86_64",
    "sdk/lib/ucrt/x86_64",
]

PYTHON_DEPS = ["cryptography"]


@dataclass(frozen=True)
class ToolInfo:
    name: str
    path: Path | None
    version: str
    major: int | None
    ok: bool


def xwin_dir() -> Path:
    return Path(
        os.environ.get("XWIN_DIR", Path.home() / ".xwin-cache" / "splat")
    ).expanduser()


def _run_version(path: str) -> str:
    for flag in ("--version", "-version"):
        try:
            result = subprocess.run(
                [path, flag], capture_output=True, text=True, timeout=5
            )
        except Exception:
            continue
        text = (result.stdout or "") + (result.stderr or "")
        if text.strip():
            return text.strip()
    return ""


def _parse_llvm_major(version_text: str) -> int | None:
    patterns = [
        r"clang version\s+(\d+)",
        r"LLVM version\s+(\d+)",
        r"LLVM\s+(\d+)",
        r"LLD\s+(\d+)",
        r"version\s+(\d+)",
    ]
    for pattern in patterns:
        match = re.search(pattern, version_text, re.IGNORECASE)
        if match:
            return int(match.group(1))
    return None


def llvm_candidates(name: str) -> list[str]:
    return [name, f"{name}-{LLVM_MAJOR}"]


def resolve_llvm_tool(name: str) -> ToolInfo:
    found: list[ToolInfo] = []
    for candidate in llvm_candidates(name):
        path = shutil.which(candidate)
        if not path:
            continue
        version = _run_version(path)
        major = _parse_llvm_major(version)
        entry = ToolInfo(
            name=name,
            path=Path(path),
            version=version.splitlines()[0] if version else "unknown version",
            major=major,
            ok=major == LLVM_MAJOR,
        )
        if entry.ok:
            return entry
        found.append(entry)
    if found:
        return found[0]
    return ToolInfo(name, None, "missing", None, False)


def resolve_presence_tool(name: str) -> ToolInfo:
    raw_path = shutil.which(name)
    version = _run_version(raw_path) if raw_path else ""
    return ToolInfo(
        name=name,
        path=Path(raw_path) if raw_path else None,
        version=(version.splitlines()[0] if version else "unknown version")
        if raw_path
        else "missing",
        major=None,
        ok=bool(raw_path),
    )


def required_tool_names(pass_list: list[str], extra_presence: list[str] | None = None):
    llvm = list(LLVM_BASE_TOOLS)
    if pass_list:
        llvm.extend(LLVM_PASS_TOOLS)

    presence = list(PRESENCE_TOOLS)
    presence.extend(extra_presence or [])
    return llvm, presence


def resolve_required_tools(
    pass_list: list[str], extra_presence: list[str] | None = None
) -> dict[str, ToolInfo]:
    llvm, presence = required_tool_names(pass_list, extra_presence)
    tools: dict[str, ToolInfo] = {}
    for name in dict.fromkeys(llvm):
        tools[name] = resolve_llvm_tool(name)
    inference_source = next(
        (
            info
            for key in ("clang-cl", "clang", "opt", "lld-link")
            if (info := tools.get(key)) and info.ok and info.path is not None
        ),
        None,
    )
    if inference_source:
        source_dir = inference_source.path.parent
        for name, info in tuple(tools.items()):
            if (
                info.path is not None
                and not info.ok
                and info.major is None
                and info.path.parent == source_dir
            ):
                tools[name] = replace(
                    info,
                    ok=True,
                    major=LLVM_MAJOR,
                    version=(
                        f"inferred LLVM {LLVM_MAJOR}.x from "
                        f"{inference_source.path.name}"
                    ),
                )
    for name in dict.fromkeys(presence):
        # Plugin requirements may repeat an LLVM tool that is already part of
        # the base toolchain. Keep its version-aware resolution instead of
        # replacing it with an unversioned PATH-only presence check.
        if name not in tools:
            tools[name] = resolve_presence_tool(name)
    return tools


def check_xwin() -> list[dict]:
    root = xwin_dir()
    result = []
    for rel in XWIN_REQUIRED_PATHS:
        path = root / rel
        result.append({"path": path, "ok": path.is_dir()})
    return result


def python_dependency_status() -> list[dict]:
    statuses = []
    for dep in PYTHON_DEPS:
        module = dep.split(";", 1)[0]
        try:
            __import__(module)
            ok = True
        except Exception:
            ok = False
        statuses.append({"name": dep, "ok": ok})
    return statuses


def print_prerequisite_hints():
    print("Install the missing prerequisites listed above, then rerun doctor.")
    print("Required tools are documented in README.md under Quickstart.")
    print(f"xwin SDK/CRT layout is expected at: {xwin_dir()}")
