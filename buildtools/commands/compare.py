from __future__ import annotations

import argparse
import struct
from dataclasses import dataclass
from pathlib import Path

from buildtools.commands.base import Command
from buildtools.console import colorize
from buildtools.errors import VelesError


@dataclass(frozen=True)
class StableRange:
    start: int
    end: int

    @property
    def size(self) -> int:
        return self.end - self.start


@dataclass(frozen=True)
class BinaryRegion:
    name: str
    start: int
    end: int


def stable_ranges(
    first: bytes,
    second: bytes,
    *,
    include_null: bool = False,
) -> tuple[StableRange, ...]:
    """Return contiguous equal-byte ranges at matching file offsets."""
    ranges: list[StableRange] = []
    start: int | None = None
    for offset, (left, right) in enumerate(zip(first, second, strict=False)):
        equal = left == right and (include_null or left != 0)
        if equal:
            if start is None:
                start = offset
        elif start is not None:
            ranges.append(StableRange(start, offset))
            start = None
    if start is not None:
        ranges.append(StableRange(start, min(len(first), len(second))))
    return tuple(ranges)


def pe_regions(path: Path, data: bytes) -> tuple[BinaryRegion, ...] | None:
    """Return PE file-offset regions for EXE/DLL files, or None when unavailable."""
    if path.suffix.lower() not in {".exe", ".dll"}:
        return None

    def unpack(fmt: str, offset: int) -> tuple[int, ...]:
        size = struct.calcsize(fmt)
        if offset < 0 or offset + size > len(data):
            raise ValueError
        return struct.unpack_from(fmt, data, offset)

    try:
        if len(data) < 0x40 or data[:2] != b"MZ":
            return None
        pe_offset = unpack("<I", 0x3C)[0]
        if data[pe_offset : pe_offset + 4] != b"PE\0\0":
            return None
        section_count = unpack("<H", pe_offset + 6)[0]
        optional_size = unpack("<H", pe_offset + 20)[0]
        optional = pe_offset + 24
        magic = unpack("<H", optional)[0]
        if magic not in {0x10B, 0x20B}:
            return None
        headers_size = unpack("<I", optional + 60)[0]
        sections_offset = optional + optional_size
        if sections_offset + section_count * 40 > len(data):
            return None

        regions: list[BinaryRegion] = []
        if headers_size:
            regions.append(BinaryRegion("PE headers", 0, min(headers_size, len(data))))
        for index in range(section_count):
            offset = sections_offset + index * 40
            raw_name = data[offset : offset + 8].split(b"\0", 1)[0]
            name = raw_name.decode("ascii", errors="replace") or f"section {index + 1}"
            raw_size, raw_offset = unpack("<II", offset + 16)
            if raw_size and raw_offset < len(data):
                regions.append(
                    BinaryRegion(
                        name,
                        raw_offset,
                        min(raw_offset + raw_size, len(data)),
                    )
                )
        return tuple(regions)
    except (ValueError, struct.error):
        return None


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="veles.py compare",
        description=(
            "Compare two final artifacts and report non-null bytes that are "
            "identical at the same file offsets."
        ),
    )
    parser.add_argument("first", type=Path, metavar="FIRST")
    parser.add_argument("second", type=Path, metavar="SECOND")
    parser.add_argument(
        "--min-run",
        type=int,
        default=5,
        metavar="BYTES",
        help="only list stable ranges at least this long (minimum/default: 5)",
    )
    parser.add_argument(
        "--include-null",
        action="store_true",
        help="include matching 00 bytes in stable ranges and totals",
    )
    parser.add_argument(
        "--no-color", action="store_true", help="disable colored output"
    )
    return parser


def _read_artifact(path: Path) -> bytes:
    try:
        return path.read_bytes()
    except OSError as exc:
        raise VelesError(f"could not read artifact {path}: {exc}") from exc


def _percentage(part: int, whole: int) -> float:
    return 100.0 if whole == 0 else part / whole * 100.0


def _preview(data: bytes, stable: StableRange, limit: int = 16) -> str:
    value = data[stable.start : min(stable.end, stable.start + limit)].hex(" ")
    return f"{value} ..." if stable.size > limit else value


def _region_name(regions: tuple[BinaryRegion, ...] | None, stable: StableRange) -> str:
    if regions is None:
        return ""
    names = [
        region.name
        for region in regions
        if stable.start < region.end and stable.end > region.start
    ]
    return " -> ".join(dict.fromkeys(names)) if names else "overlay/unmapped"


def _section_label(
    first_regions: tuple[BinaryRegion, ...] | None,
    second_regions: tuple[BinaryRegion, ...] | None,
    stable: StableRange,
) -> str:
    first_name = _region_name(first_regions, stable)
    second_name = _region_name(second_regions, stable)
    if not first_name and not second_name:
        return ""
    if first_name == second_name:
        return first_name
    return f"first: {first_name or 'n/a'}; second: {second_name or 'n/a'}"


def _heading(text: str, color: bool) -> None:
    print(colorize(text, "blue", color))


def run(argv: list[str]) -> int:
    args = _parser().parse_args(argv)
    if args.min_run < 5:
        raise VelesError("--min-run must be at least 5")

    use_color = not args.no_color
    first = _read_artifact(args.first)
    second = _read_artifact(args.second)
    overlap = min(len(first), len(second))
    ranges = stable_ranges(first, second, include_null=args.include_null)
    same = sum(stable.size for stable in ranges)
    ignored_nulls = (
        0
        if args.include_null
        else sum(left == right == 0 for left, right in zip(first, second, strict=False))
    )
    compared = overlap - ignored_nulls
    changed = compared - same
    displayed = tuple(stable for stable in ranges if stable.size >= args.min_run)
    first_regions = pe_regions(args.first, first)
    second_regions = pe_regions(args.second, second)

    _heading("Artifact comparison", use_color)
    print(f"  first   {colorize(args.first, 'white', use_color)} ({len(first)} bytes)")
    print(
        f"  second  {colorize(args.second, 'white', use_color)} ({len(second)} bytes)"
    )
    print()
    print(
        colorize("  stable  ", "green", use_color)
        + f"{same}/{compared} compared bytes "
        + colorize(f"({_percentage(same, compared):.2f}%)", "green", use_color)
    )
    print(
        colorize("  changed ", "yellow", use_color)
        + f"{changed}/{compared} compared bytes"
    )
    if ignored_nulls:
        print(
            colorize("  ignored ", "cyan", use_color) + f"{ignored_nulls} null matches"
        )
    if len(first) != len(second):
        longer = "first" if len(first) > len(second) else "second"
        difference = abs(len(first) - len(second))
        print(
            colorize("  outside ", "red", use_color)
            + f"{longer} has {difference} more bytes"
        )

    print()
    _heading(f"Stable ranges · minimum {args.min_run} bytes", use_color)
    for stable in displayed:
        inclusive_end = stable.end - 1
        section = _section_label(first_regions, second_regions, stable)
        location = f"0x{stable.start:08x}–0x{inclusive_end:08x}"
        size = colorize(f"{stable.size:>6} B", "green", use_color)
        suffix = f"  {colorize(section, 'cyan', use_color)}" if section else ""
        print(f"  {colorize(location, 'blue', use_color)}  {size}{suffix}")
        print(f"    {colorize(_preview(first, stable), 'white', use_color)}")
    if not displayed:
        print(
            colorize("  No stable ranges meet the minimum length.", "yellow", use_color)
        )
    return 0


COMMAND = Command("compare", "report stable bytes between two artifacts", run)
