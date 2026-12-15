from __future__ import annotations

import os
import random
import shutil
import subprocess
from pathlib import Path

import pytest

from plugins.pipeline.compression.plugin import HEADER, lz4_compress

ROOT = Path(__file__).parents[2]
SOURCE = ROOT / "plugins/pipeline/compression/src/compression_decode.c"
PLUGIN_INCLUDE = ROOT / "plugins/pipeline/compression/include"


def _compiler() -> str:
    compiler = shutil.which("clang") or shutil.which("gcc") or shutil.which("cc")
    if compiler is None:
        pytest.skip("a host C compiler is required for the native decoder test")
    return compiler


def _write_shims(root: Path) -> None:
    (root / "lib").mkdir(parents=True)
    (root / "Windows.h").write_text(
        """#pragma once
#include <stddef.h>
#include <stdint.h>
typedef uint8_t BYTE;
typedef uint8_t *PBYTE;
typedef uint16_t WORD;
typedef uint32_t DWORD;
typedef int BOOL;
typedef void *PVOID;
typedef void *HANDLE;
typedef size_t SIZE_T;
#define IN
#define OUT
"""
    )
    (root / "loader_types.h").write_text(
        """#pragma once
#include <Windows.h>
typedef void *PInstance;
typedef struct {
    unsigned char category;
    unsigned long code;
    const char *message;
} Result;
#define STATUS_OK 0
#define STATUS_APP 3
#define RESULT_OK ((Result){STATUS_OK, 0, NULL})
#define RESULT_APP(text) ((Result){STATUS_APP, 0, (text)})
#define RESULT_FAILED(result) ((result).category != STATUS_OK)
"""
    )
    (root / "config.h").write_text("#pragma once\n")
    (root / "lib/cstdlib.h").write_text(
        """#pragma once
#include <Windows.h>
void *mem_cpy(void *dst, const void *src, SIZE_T size);
"""
    )
    (root / "lib/hooks.h").write_text(
        """#pragma once
#include <Windows.h>
#include <stdlib.h>
static inline HANDLE GetProcessHeap(void) { return (HANDLE)(uintptr_t)1; }
static inline PVOID HeapAlloc(HANDLE heap, DWORD flags, SIZE_T size) {
    (void)heap; (void)flags; return malloc(size);
}
static inline BOOL HeapFree(HANDLE heap, DWORD flags, PVOID memory) {
    (void)heap; (void)flags; free(memory); return 1;
}
"""
    )
    (root / "lib/log.h").write_text(
        """#pragma once
#define DSUCC(...) do { } while (0)
"""
    )


def _build_decoder(tmp_path: Path, method: int) -> Path:
    shim = tmp_path / "shim"
    _write_shims(shim)
    harness = tmp_path / "harness.c"
    harness.write_text(
        """#include <stdio.h>
#include <stdlib.h>
#include <Windows.h>
#include "pipeline/compression.h"

void *mem_cpy(void *dst, const void *src, SIZE_T size) {
    BYTE *out = (BYTE *)dst;
    const BYTE *in = (const BYTE *)src;
    for (SIZE_T i = 0; i < size; i++) out[i] = in[i];
    return dst;
}

int main(int argc, char **argv) {
    if (argc != 3) return 2;
    FILE *source = fopen(argv[1], "rb");
    if (source == NULL) return 2;
    if (fseek(source, 0, SEEK_END) != 0) return 2;
    long signed_size = ftell(source);
    if (signed_size < 0 || fseek(source, 0, SEEK_SET) != 0) return 2;
    SIZE_T size = (SIZE_T)signed_size;
    PBYTE input = (PBYTE)malloc(size == 0 ? 1 : size);
    if (input == NULL) return 2;
    if (size != 0 && fread(input, 1, size, source) != size) return 2;
    fclose(source);

    PBYTE output = NULL;
    SIZE_T output_size = 0;
    Result result = decode_compression(NULL, input, size, &output, &output_size);
    free(input);
    if (RESULT_FAILED(result)) {
        if (result.message != NULL) fprintf(stderr, "%s\\n", result.message);
        return 1;
    }

    FILE *destination = fopen(argv[2], "wb");
    if (destination == NULL) return 2;
    if (output_size != 0 && fwrite(output, 1, output_size, destination) != output_size) return 2;
    fclose(destination);
    free(output);
    return 0;
}
"""
    )
    executable = tmp_path / f"compression_decoder_{method}"
    command = [
        _compiler(),
        "-std=c11",
        "-O2",
        "-Wall",
        "-Wextra",
        "-Werror",
        f"-DCOMPRESSION={method}",
        f"-I{shim}",
        f"-I{PLUGIN_INCLUDE}",
        str(harness),
        str(SOURCE),
        "-o",
        str(executable),
    ]
    subprocess.run(command, check=True, capture_output=True, text=True)
    return executable


def _decode(
    executable: Path, artifact: bytes, tmp_path: Path
) -> subprocess.CompletedProcess:
    source = tmp_path / "artifact.bin"
    destination = tmp_path / "decoded.bin"
    source.write_bytes(artifact)
    destination.unlink(missing_ok=True)
    result = subprocess.run(
        [str(executable), str(source), str(destination)],
        capture_output=True,
        text=True,
    )
    result.decoded = destination.read_bytes() if destination.exists() else None
    return result


def _artifact(original_size: int, body: bytes, padding: bytes = b"") -> bytes:
    return HEADER.pack(original_size, len(body)) + body + padding


def _corpus() -> list[bytes]:
    rng = random.Random(0xC10A)
    cases = [
        b"",
        b"A",
        b"AAAA",
        b"a" * 70_000,
        b"ABABABAB" * 2_000,
        bytes(range(12)),
        bytes(range(17)),
        b"\x00" * 65_535 + b"tail",
    ]
    for size in (5, 11, 12, 13, 64, 255, 256, 4096, 65_536):
        cases.append(bytes(rng.getrandbits(8) for _ in range(size)))
    for _ in range(100):
        size = rng.randrange(0, 8192)
        alphabet = rng.randrange(1, 257)
        cases.append(bytes(rng.randrange(alphabet) for _ in range(size)))
    return cases


def test_actual_c_lz4_decoder_round_trips_encoder_output(tmp_path):
    decoder = _build_decoder(tmp_path, method=0)
    for index, original in enumerate(_corpus()):
        body = lz4_compress(original)
        artifact = _artifact(original_size=len(original), body=body)
        result = _decode(decoder, artifact, tmp_path)
        assert result.returncode == 0, f"case {index}: {result.stderr}"
        assert result.decoded == original, f"case {index}"


def test_actual_c_store_decoder_round_trips_payloads(tmp_path):
    decoder = _build_decoder(tmp_path, method=1)
    for index, original in enumerate(_corpus()):
        artifact = _artifact(original_size=len(original), body=original)
        result = _decode(decoder, artifact, tmp_path)
        assert result.returncode == 0, f"case {index}: {result.stderr}"
        assert result.decoded == original, f"case {index}"


def test_actual_c_lz4_decoder_rejects_malformed_artifacts(tmp_path):
    decoder = _build_decoder(tmp_path, method=0)
    valid_short = lz4_compress(b"short")
    valid_run = lz4_compress(b"x" * 64)
    malformed = [
        b"",
        HEADER.pack(512 * 1024 * 1024 + 1, 0),
        _artifact(100, valid_short),
        HEADER.pack(64, len(valid_run)) + valid_run[:-1],
        _artifact(8, bytes((0x00, 0x00, 0x00))),
        _artifact(8, bytes((0x00, 0x01, 0x00))),
        _artifact(64, os.urandom(64)),
        _artifact(5, valid_short, b"\x01"),
        _artifact(5, valid_short, b"\0"),
        _artifact(5, valid_short, b"\0" * 16),
    ]
    for index, artifact in enumerate(malformed):
        result = _decode(decoder, artifact, tmp_path)
        assert result.returncode == 1, f"malformed case {index} was accepted"


def test_actual_c_store_decoder_rejects_size_mismatch(tmp_path):
    decoder = _build_decoder(tmp_path, method=1)
    result = _decode(decoder, _artifact(3, b"four"), tmp_path)
    assert result.returncode == 1
