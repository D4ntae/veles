import struct
from pathlib import Path

from buildtools.commands.compare import (
    BinaryRegion,
    StableRange,
    pe_regions,
    stable_ranges,
)


def test_stable_ranges_find_non_null_equal_bytes_at_matching_offsets():
    assert stable_ranges(b"ABCDE\0FGHIJ", b"ABCDE\0xGHIJ") == (
        StableRange(0, 5),
        StableRange(7, 11),
    )


def test_stable_ranges_can_include_matching_null_bytes():
    assert stable_ranges(b"AB\0CD", b"AB\0CD", include_null=True) == (
        StableRange(0, 5),
    )


def test_stable_ranges_only_compare_the_shared_length():
    assert stable_ranges(b"same-tail", b"same") == (StableRange(0, 4),)


def test_stable_ranges_handle_empty_and_entirely_different_artifacts():
    assert stable_ranges(b"", b"") == ()
    assert stable_ranges(b"abc", b"XYZ") == ()


def test_pe_regions_map_headers_and_raw_sections():
    data = bytearray(0x400)
    data[:2] = b"MZ"
    struct.pack_into("<I", data, 0x3C, 0x80)
    data[0x80:0x84] = b"PE\0\0"
    struct.pack_into("<H", data, 0x86, 1)
    struct.pack_into("<H", data, 0x94, 0xF0)
    struct.pack_into("<H", data, 0x98, 0x20B)
    struct.pack_into("<I", data, 0x98 + 60, 0x200)
    section = 0x98 + 0xF0
    data[section : section + 8] = b".text\0\0\0"
    struct.pack_into("<II", data, section + 16, 0x200, 0x200)

    assert pe_regions(Path("artifact.exe"), bytes(data)) == (
        BinaryRegion("PE headers", 0, 0x200),
        BinaryRegion(".text", 0x200, 0x400),
    )
    assert pe_regions(Path("artifact.bin"), bytes(data)) is None
