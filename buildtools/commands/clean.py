from __future__ import annotations

import argparse
from pathlib import Path

from buildtools import CACHE_DIR, DIST_DIR
from buildtools.clean import clean_build_directory, validate_build_directory
from buildtools.commands.base import Command
from buildtools.errors import VelesError


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="veles.py clean",
        description="Remove build cache and distribution directories without resolving a build.",
    )
    parser.add_argument(
        "--cache-dir",
        "--build-dir",
        dest="build_dir",
        type=Path,
        metavar="PATH",
        default=CACHE_DIR,
        help="build cache directory to remove (default: cache/)",
    )
    parser.add_argument(
        "--dist-dir",
        type=Path,
        metavar="PATH",
        default=DIST_DIR,
        help="distribution directory to remove (default: dist/)",
    )
    return parser


def run(argv: list[str]) -> int:
    args = _parser().parse_args(argv)
    try:
        # Validate every target before deleting any of them.
        directories = tuple(
            dict.fromkeys(
                validate_build_directory(path)
                for path in (args.build_dir, args.dist_dir)
            )
        )
        results = tuple(clean_build_directory(path) for path in directories)
    except (OSError, ValueError) as exc:
        raise VelesError(str(exc)) from exc
    for path, removed in zip(directories, results, strict=True):
        print(f"{'removed' if removed else 'already clean'}: {path}")
    return 0


COMMAND = Command("clean", "remove build cache and distribution directories", run)
