from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
import pytest

from plugins.pipeline.aes.plugin import prepare_stage

ROOT = Path(__file__).parents[2]
AES_DECODE_SOURCE = ROOT / "plugins/pipeline/aes/src/aes_decode.c"
AES_SOURCE = ROOT / "src/lib/aes.c"
PLUGIN_INCLUDE = ROOT / "plugins/pipeline/aes/include"
CORE_INCLUDE = ROOT / "include"
KEY_HEX = "00112233445566778899aabbccddeeff"
KEY = bytes.fromhex(KEY_HEX)


class Config:
    @staticmethod
    def get(key, expected_type):
        assert expected_type is str
        return {
            "instance.aes_key": KEY_HEX,
            "pipeline.aes.keying_method": "none",
        }[key]


def _compiler() -> str:
    compiler = shutil.which("clang") or shutil.which("gcc") or shutil.which("cc")
    if compiler is None:
        pytest.skip("a host C compiler is required for the native AES decoder test")
    return compiler


def _write_shims(root: Path) -> None:
    (root / "lib").mkdir(parents=True)
    windows_header = """#pragma once
#include <stddef.h>
#include <stdint.h>
typedef uint8_t BYTE;
typedef uint8_t *PBYTE;
typedef uint32_t DWORD;
typedef char CHAR;
typedef int BOOL;
typedef void *PVOID;
typedef size_t SIZE_T;
#define IN
#define OUT
#define TRUE 1
#define FALSE 0
static inline void *RtlSecureZeroMemory(void *memory, SIZE_T size) {
    volatile BYTE *out = (volatile BYTE *)memory;
    while (size--) *out++ = 0;
    return memory;
}
"""
    (root / "Windows.h").write_text(windows_header)
    (root / "windows.h").write_text("#pragma once\n#include <Windows.h>\n")
    (root / "lib/result.h").write_text(
        """#pragma once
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
    (root / "loader_types.h").write_text(
        """#pragma once
#include <Windows.h>
#include "lib/result.h"
typedef void *PInstance;
"""
    )
    (root / "config.h").write_text(
        """#pragma once
#define AES_KEYING_NONE 0
#define AES_KEYING 0
"""
    )
    (root / "instance.h").write_text(
        """#pragma once
#include "loader_types.h"
Result instance_get_exact(const void *instance, const CHAR *key, PVOID output, SIZE_T expected_size);
"""
    )
    (root / "lib/cstdlib.h").write_text(
        """#pragma once
#include <Windows.h>
void *mem_cpy(void *dst, const void *src, SIZE_T size);
"""
    )
    (root / "lib/hashing.h").write_text("#pragma once\n")
    (root / "lib/log.h").write_text(
        """#pragma once
#define DSUCC(...) do { } while (0)
"""
    )


def _build_decoder(tmp_path: Path) -> Path:
    shim = tmp_path / "shim"
    _write_shims(shim)
    harness = tmp_path / "harness.c"
    harness.write_text(
        """#include <stdio.h>
#include <stdlib.h>
#include <Windows.h>
#include "pipeline/aes.h"

static const BYTE TEST_KEY[16] = {
    0x00, 0x11, 0x22, 0x33, 0x44, 0x55, 0x66, 0x77,
    0x88, 0x99, 0xaa, 0xbb, 0xcc, 0xdd, 0xee, 0xff
};

void *mem_cpy(void *dst, const void *src, SIZE_T size) {
    BYTE *out = (BYTE *)dst;
    const BYTE *in = (const BYTE *)src;
    for (SIZE_T i = 0; i < size; i++) out[i] = in[i];
    return dst;
}

Result instance_get_exact(const void *instance, const CHAR *key, PVOID output, SIZE_T expected_size) {
    (void)instance; (void)key;
    if (expected_size != sizeof(TEST_KEY)) return RESULT_APP("wrong key size");
    mem_cpy(output, TEST_KEY, sizeof(TEST_KEY));
    return RESULT_OK;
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
    Result result = decode_aes((PInstance)1, input, size, &output, &output_size);
    if (RESULT_FAILED(result)) {
        if (result.message != NULL) fprintf(stderr, "%s\\n", result.message);
        free(input);
        return 1;
    }

    FILE *destination = fopen(argv[2], "wb");
    if (destination == NULL) return 2;
    if (output_size != 0 && fwrite(output, 1, output_size, destination) != output_size) return 2;
    fclose(destination);
    free(input);
    return 0;
}
"""
    )
    executable = tmp_path / "aes_decoder"
    command = [
        _compiler(),
        "-std=c11",
        "-O2",
        "-Wall",
        "-Wextra",
        "-Werror",
        f"-I{shim}",
        f"-I{PLUGIN_INCLUDE}",
        f"-I{CORE_INCLUDE}",
        str(harness),
        str(AES_DECODE_SOURCE),
        str(AES_SOURCE),
        "-o",
        str(executable),
    ]
    subprocess.run(command, check=True, capture_output=True, text=True)
    return executable


def _decode(executable: Path, artifact: bytes, tmp_path: Path):
    source = tmp_path / "artifact.bin"
    destination = tmp_path / "decoded.bin"
    source.write_bytes(artifact)
    destination.unlink(missing_ok=True)
    result = subprocess.run(
        [str(executable), str(source), str(destination)],
        capture_output=True,
        text=True,
    )
    decoded = destination.read_bytes() if destination.exists() else None
    return result, decoded


def _encrypt_plaintext(plaintext: bytes) -> bytes:
    assert len(plaintext) % 16 == 0
    iv = bytes(range(16))
    encryptor = Cipher(algorithms.AES(KEY), modes.CBC(iv)).encryptor()
    return iv + encryptor.update(plaintext) + encryptor.finalize()


def test_actual_c_aes_decoder_restores_exact_stage_input(tmp_path):
    decoder = _build_decoder(tmp_path)
    stage = prepare_stage(Config(), require_reproducible=True)
    for size in (0, 1, 7, 8, 15, 16, 17, 31, 32, 255, 4096):
        original = bytes((index * 37) & 0xFF for index in range(size))
        result, decoded = _decode(decoder, stage.encode(original), tmp_path)
        assert result.returncode == 0, result.stderr
        assert decoded == original


def test_actual_c_aes_decoder_rejects_invalid_length_and_padding(tmp_path):
    decoder = _build_decoder(tmp_path)
    excessive_padding = (0).to_bytes(8, "little") + bytes(24)
    nonzero_padding = (0).to_bytes(8, "little") + b"\x01" + bytes(7)
    oversized_length = (100).to_bytes(8, "little") + bytes(8)

    for plaintext in (excessive_padding, nonzero_padding, oversized_length):
        result, decoded = _decode(decoder, _encrypt_plaintext(plaintext), tmp_path)
        assert result.returncode == 1
        assert decoded is None
