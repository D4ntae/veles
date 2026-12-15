import struct
import subprocess
import sys
from pathlib import Path


CLI = Path(__file__).resolve().parents[2] / "veles.py"


def invoke_compare(
    root: Path,
    *arguments: object,
    color: bool = False,
) -> subprocess.CompletedProcess[str]:
    options = [] if color else ["--no-color"]
    return subprocess.run(
        [
            sys.executable,
            str(CLI),
            "compare",
            *options,
            *(str(value) for value in arguments),
        ],
        cwd=root,
        capture_output=True,
        text=True,
        timeout=10,
    )


def minimal_pe(section_data: bytes) -> bytes:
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
    data[0x200 : 0x200 + len(section_data)] = section_data
    return bytes(data)


def test_compare_cli_ignores_nulls_and_uses_five_byte_default(tmp_path):
    first = tmp_path / "first.bin"
    second = tmp_path / "second.bin"
    first.write_bytes(b"ABCDE\0xGHIJK")
    second.write_bytes(b"ABCDE\0yGHIJK!")

    result = invoke_compare(tmp_path, first, second)

    assert result.returncode == 0, result.stderr
    assert result.stderr == ""
    assert "10/11 compared bytes (90.91%)" in result.stdout
    assert "1/11 compared bytes" in result.stdout
    assert "1 null matches" in result.stdout
    assert "second has 1 more bytes" in result.stdout
    assert "Stable ranges · minimum 5 bytes" in result.stdout
    assert "0x00000000–0x00000004" in result.stdout
    assert "0x00000007–0x0000000b" in result.stdout


def test_compare_cli_can_include_null_matches(tmp_path):
    first = tmp_path / "first.bin"
    second = tmp_path / "second.bin"
    first.write_bytes(b"ABCDE\0FGHIJ")
    second.write_bytes(b"ABCDE\0FGHIJ")

    result = invoke_compare(tmp_path, first, second, "--include-null")

    assert result.returncode == 0, result.stderr
    assert "11/11 compared bytes (100.00%)" in result.stdout
    assert "null matches" not in result.stdout
    assert "0x00000000–0x0000000a" in result.stdout


def test_compare_cli_labels_pe_sections(tmp_path):
    first = tmp_path / "first.exe"
    second = tmp_path / "second.dll"
    first.write_bytes(minimal_pe(b"ABCDEFGHIJKLMNOP"))
    second.write_bytes(minimal_pe(b"ABCDEFGHIJKLMNOP"))

    result = invoke_compare(tmp_path, first, second)

    assert result.returncode == 0, result.stderr
    assert ".text" in result.stdout
    assert "0x00000200–0x0000020f" in result.stdout


def test_compare_cli_emits_color_by_default(tmp_path):
    first = tmp_path / "first.bin"
    second = tmp_path / "second.bin"
    first.write_bytes(b"ABCDE")
    second.write_bytes(b"ABCDE")

    result = invoke_compare(tmp_path, first, second, color=True)

    assert result.returncode == 0, result.stderr
    assert "\x1b[" in result.stdout


def test_compare_cli_rejects_unreadable_paths_and_small_minimum(tmp_path):
    missing = invoke_compare(tmp_path, tmp_path / "missing", tmp_path / "other")
    assert missing.returncode == 1
    assert missing.stderr.startswith("error: could not read artifact")
    assert "Traceback" not in missing.stderr

    first = tmp_path / "first.bin"
    second = tmp_path / "second.bin"
    first.write_bytes(b"ABCDE")
    second.write_bytes(b"ABCDE")
    invalid = invoke_compare(tmp_path, first, second, "--min-run", 4)
    assert invalid.returncode == 1
    assert invalid.stderr == "error: --min-run must be at least 5\n"
