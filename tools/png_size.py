#!/usr/bin/env python3
"""Create a valid PNG file with an exact size specified in megabytes."""

import argparse
import hashlib
import math
import struct
import zlib
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
MAX_CHUNK_DATA = (1 << 31) - 1
# Keep peak memory reasonable while putting a useful map pattern in ordinary-sized
# output files. The rest of an exact-size file is low-entropy ancillary padding.
MAX_PATTERN_DATA = 16 * 1024 * 1024


def map_rows(side: int) -> bytes:
    """Return low-entropy grayscale scanlines resembling a terrain map."""
    # Build a coarse deterministic height field, then smooth it into large land
    # forms. Upscaling the field in blocks and quantizing elevations creates
    # contour-like regions that compress much better than pixel noise.
    grid_side = max(4, (side + 7) // 8 + 1)
    heights = [0] * (grid_side * grid_side)
    for y in range(grid_side):
        for x in range(grid_side):
            value = (x * 374761393 + y * 668265263 + 0x9E3779B9) & 0xFFFFFFFF
            value = ((value ^ (value >> 13)) * 1274126177) & 0xFFFFFFFF
            heights[y * grid_side + x] = (value ^ (value >> 16)) & 0xFF

    for _ in range(5):
        smoothed = [0] * len(heights)
        for y in range(grid_side):
            above = max(0, y - 1) * grid_side
            row = y * grid_side
            below = min(grid_side - 1, y + 1) * grid_side
            for x in range(grid_side):
                left = max(0, x - 1)
                right = min(grid_side - 1, x + 1)
                smoothed[row + x] = (
                    heights[row + x] * 4
                    + heights[row + left]
                    + heights[row + right]
                    + heights[above + x]
                    + heights[below + x]
                ) // 8
        heights = smoothed

    low, high = min(heights), max(heights)
    span = max(1, high - low)
    # Vary the number of contour shades from 16 at the top, to 32 in the
    # middle, and back to 16 at the bottom. Their theoretical entropy therefore
    # forms a broad 4 -> 5 -> 4 bit band instead of staying flat everywhere.
    palette = tuple(16 + level * 7 for level in range(32))
    scaled_rows = []
    for y in range(grid_side):
        position = y / max(1, grid_side - 1)
        band = 1.0 - abs(2.0 * position - 1.0)
        level_count = 16 + round(16 * band)
        row = heights[y * grid_side : (y + 1) * grid_side]
        shades = []
        for value in row:
            level = min(
                level_count - 1,
                (value - low) * level_count // (span + 1),
            )
            palette_index = round(level * 31 / (level_count - 1))
            shades.append(palette[palette_index])
        scaled_rows.append(
            bytes(
                shades[min(grid_side - 1, x * grid_side // side)] for x in range(side)
            )
        )

    return b"".join(
        b"\x00" + scaled_rows[min(grid_side - 1, y * grid_side // side)]
        for y in range(side)
    )


def chunk(chunk_type: bytes, data: bytes) -> bytes:
    """Return one complete PNG chunk."""
    crc = zlib.crc32(chunk_type)
    crc = zlib.crc32(data, crc)
    return struct.pack(">I", len(data)) + chunk_type + data + struct.pack(">I", crc)


def base_png_parts(target_size: int) -> tuple[bytes, bytes]:
    """Return a grayscale terrain PNG, before and after padding chunks."""
    # PNG framing excluding the compressed IDAT payload is 57 bytes. Reserve
    # another 12 bytes so any leftover can be represented by a padding chunk.
    available = max(0, min(target_size - 69, MAX_PATTERN_DATA))
    side = max(1, math.isqrt(available))

    image_data = zlib.compress(map_rows(side), level=9)
    # Color type 0 is grayscale: every pixel consists of one luminance byte.
    ihdr = struct.pack(">IIBBBBB", side, side, 8, 0, 0, 0, 0)
    before_padding = PNG_SIGNATURE + chunk(b"IHDR", ihdr) + chunk(b"IDAT", image_data)
    after_padding = chunk(b"IEND", b"")
    return before_padding, after_padding


def write_padding_chunk(output, data_length: int) -> None:
    """Write deterministic padding whose local entropy follows a 4–5–4 band."""
    chunk_type = b"npAD"
    output.write(struct.pack(">I", data_length))
    output.write(chunk_type)

    crc = zlib.crc32(chunk_type)
    position = 0
    # Use about 32 samples across normal files so an entropy plot shows a
    # smooth band, while bounding loop overhead for very large files.
    segment_size = max(4096, min(64 * 1024, (data_length + 31) // 32))
    source = hashlib.shake_256(b"png-size deterministic padding").digest(segment_size)
    translated_blocks: dict[int, bytes] = {}

    while position < data_length:
        piece_length = min(segment_size, data_length - position)
        midpoint = (position + piece_length / 2) / max(1, data_length)
        band = 1.0 - abs(2.0 * midpoint - 1.0)
        # Uniform distributions over 16 and 32 symbols have exactly 4 and 5
        # bits of entropy respectively; intermediate segments transition
        # gradually between those bounds.
        symbol_count = 16 + round(16 * band)
        if symbol_count not in translated_blocks:
            table = bytes(value % symbol_count for value in range(256))
            translated_blocks[symbol_count] = source.translate(table)
        piece = translated_blocks[symbol_count][:piece_length]
        output.write(piece)
        crc = zlib.crc32(piece, crc)
        position += piece_length

    output.write(struct.pack(">I", crc & 0xFFFFFFFF))


def create_png(size_mb: Decimal, output_path: Path, binary_mb: bool = False) -> int:
    bytes_per_mb = 1024 * 1024 if binary_mb else 1_000_000
    target_size = int(
        (size_mb * bytes_per_mb).to_integral_value(rounding=ROUND_HALF_UP)
    )

    before_padding, after_padding = base_png_parts(target_size)
    base_size = len(before_padding) + len(after_padding)
    remaining_size = target_size - base_size

    if remaining_size < 0 or 0 < remaining_size < 12:
        raise ValueError(
            f"Cannot create a PNG of exactly {target_size} bytes; "
            f"use {base_size} bytes or at least {base_size + 12} bytes."
        )

    # Each padding chunk adds 12 bytes of framing in addition to its data.
    chunk_count = (
        (remaining_size + MAX_CHUNK_DATA + 11) // (MAX_CHUNK_DATA + 12)
        if remaining_size
        else 0
    )
    padding_data_size = remaining_size - 12 * chunk_count
    if padding_data_size < 0:
        raise ValueError("The requested output size is too small.")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("wb") as output:
        output.write(before_padding)
        for index in range(chunk_count):
            data_length = min(MAX_CHUNK_DATA, padding_data_size)
            write_padding_chunk(output, data_length)
            padding_data_size -= data_length
        output.write(after_padding)

    return target_size


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Create a valid PNG with an exact file size in MB."
    )
    parser.add_argument("size", nargs="?", help="desired file size in MB")
    parser.add_argument("-o", "--output", default="output.png", help="output path")
    parser.add_argument(
        "--binary",
        action="store_true",
        help="interpret MB as 1,048,576 bytes instead of 1,000,000 bytes",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    raw_size = args.size if args.size is not None else input("Size in MB: ").strip()

    try:
        size_mb = Decimal(raw_size)
        if not size_mb.is_finite() or size_mb <= 0:
            raise ValueError
    except (InvalidOperation, ValueError):
        raise SystemExit("Error: size must be a positive number.")

    try:
        target_size = create_png(size_mb, Path(args.output), args.binary)
    except (OSError, ValueError) as error:
        raise SystemExit(f"Error: {error}") from error

    print(f"Created {args.output} ({target_size:,} bytes).")


if __name__ == "__main__":
    main()
