from __future__ import annotations

import os
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from buildtools.console import BOLD, RESET


@dataclass(frozen=True)
class RunResult:
    returncode: int
    output: str


def _make_environment() -> dict[str, str]:
    environment = os.environ.copy()
    for name in ("GNUMAKEFLAGS", "MAKEFLAGS", "MAKEOVERRIDES", "MFLAGS"):
        environment.pop(name, None)
    return environment


def run_make(
    make: str,
    makefile: Path,
    working_directory: Path,
    verbosity: int,
    jobs: int = 1,
) -> RunResult:
    """Compile the resolved graph using its generated backend."""
    if jobs < 1:
        raise ValueError("jobs must be at least 1")
    cmd = [make, f"-j{jobs}", "-f", str(makefile), "all"]
    environment = _make_environment()
    if verbosity >= 2:
        print(f"{BOLD}running:{RESET} {' '.join(cmd)}\n")
        process = subprocess.Popen(
            cmd,
            cwd=working_directory,
            env=environment,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
        chunks: list[str] = []
        assert process.stdout is not None
        with process.stdout:
            for line in process.stdout:
                print(line, end="")
                chunks.append(line)
        return RunResult(process.wait(), "".join(chunks))

    result = subprocess.run(
        cmd,
        cwd=working_directory,
        env=environment,
        capture_output=True,
        text=True,
    )
    output = (result.stdout or "") + (result.stderr or "")
    if result.returncode != 0:
        if result.stdout:
            print(result.stdout, end="")
        if result.stderr:
            print(result.stderr, end="", file=sys.stderr)
    return RunResult(result.returncode, output)
