from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from buildtools import ROOT
from buildtools.core import TransformContext
from buildtools.errors import VelesError
from buildtools.providers import ShellcodeProvider


PROVIDER_DIR = Path(__file__).parent


def _run(command: list[str], ctx: TransformContext, label: str) -> None:
    if ctx.verbosity >= 2:
        print(f"{label}: {' '.join(command)}")
        result = subprocess.run(command, cwd=ROOT)
    else:
        result = subprocess.run(
            command,
            cwd=ROOT,
            capture_output=True,
            text=True,
        )
    if result.returncode == 0:
        return
    if result.stdout:
        print(result.stdout, end="")
    if result.stderr:
        print(result.stderr, end="", file=sys.stderr)
    raise VelesError(
        f"{label} failed with status {result.returncode}", result.returncode
    )


class CrystalPalaceProvider(ShellcodeProvider):
    provider_id = "crystal-palace"

    def convert(self, ctx: TransformContext, artifact: Path) -> Path:
        provider_build = ctx.build_dir / "providers" / "crystal-palace"
        pic_object = provider_build / "loader.x64.o"
        output = ctx.build_dir / "veles.bin"
        _run(
            [
                ctx.tools["make"],
                "-C",
                str(PROVIDER_DIR),
                f"ROOT={ROOT}",
                f"BUILD_DIR={provider_build}",
                f"OUT={pic_object}",
                f"PIC_CC={ctx.tools['x86_64-w64-mingw32-gcc']}",
                f"PIC_LD={ctx.tools['x86_64-w64-mingw32-ld']}",
            ],
            ctx,
            "Crystal Palace loader",
        )
        _run(
            [
                ctx.tools["cpl"],
                "link",
                str(PROVIDER_DIR / "loader.spec"),
                str(artifact),
                str(output),
                f"%PIC_OBJECT={pic_object}",
            ],
            ctx,
            "Crystal Palace conversion",
        )
        return output


PROVIDER = CrystalPalaceProvider()
