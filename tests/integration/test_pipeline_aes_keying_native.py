from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

from plugins.pipeline.aes.plugin import prepare_stage

ROOT = Path(__file__).parents[2]
AES_DECODE_SOURCE = ROOT / "plugins/pipeline/aes/src/aes_decode.c"
AES_SOURCE = ROOT / "src/lib/aes.c"
HASHING_SOURCE = ROOT / "src/lib/hashing.c"
PLUGIN_INCLUDE = ROOT / "plugins/pipeline/aes/include"
CORE_INCLUDE = ROOT / "include"
KEY_HEX = "00112233445566778899aabbccddeeff"
ENVIRONMENT_VALUE = "Corp.Example-123"


class Config:
    @staticmethod
    def get(key, expected_type):
        assert expected_type is str
        return {
            "instance.aes_key": KEY_HEX,
            "pipeline.aes.keying_method": "domain",
            "pipeline.aes.keying_env_value": ENVIRONMENT_VALUE,
        }.get(key)

    @staticmethod
    def require(key, expected_type):
        assert expected_type is str
        return Config.get(key, expected_type)


def _compiler() -> str:
    compiler = shutil.which("clang") or shutil.which("gcc") or shutil.which("cc")
    if compiler is None:
        pytest.skip("a host C compiler is required for the native AES keying test")
    return compiler


def _write_shims(root: Path) -> None:
    (root / "lib").mkdir(parents=True)
    windows_header = """#pragma once
#include <stddef.h>
#include <stdint.h>
#include <string.h>
typedef uint8_t BYTE;
typedef uint8_t *PBYTE;
typedef uint32_t DWORD;
typedef char CHAR;
typedef int BOOL;
typedef void *PVOID;
typedef void *HANDLE;
typedef size_t SIZE_T;
typedef wchar_t WCHAR;
#define IN
#define OUT
#define TRUE 1
#define FALSE 0
#define ComputerNameDnsDomain 2
BOOL GetComputerNameExA(int name, CHAR *buffer, DWORD *size);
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
#define AES_KEYING_DOMAIN 1
#define AES_KEYING 1
"""
    )
    (root / "instance.h").write_text(
        """#pragma once
#include <loader_types.h>
Result instance_get_exact(const void *instance, const CHAR *key, PVOID output, SIZE_T expected_size);
"""
    )
    (root / "lib/cstdlib.h").write_text(
        """#pragma once
#include <Windows.h>
void *mem_cpy(void *dst, const void *src, SIZE_T size);
"""
    )
    (root / "lib/log.h").write_text(
        """#pragma once
#define DSUCC(...) do { } while (0)
#define DINFO(...) do { } while (0)
"""
    )


def _build_decoder(tmp_path: Path) -> Path:
    shim = tmp_path / "shim"
    _write_shims(shim)
    harness = tmp_path / "harness.c"
    harness.write_text(
        """#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <Windows.h>
#include "pipeline/aes.h"

static BYTE PACKED_KEY[16];
static const char *environment_value;

void *mem_cpy(void *dst, const void *src, SIZE_T size) {
    BYTE *out = (BYTE *)dst;
    const BYTE *in = (const BYTE *)src;
    for (SIZE_T i = 0; i < size; i++) out[i] = in[i];
    return dst;
}

BOOL GetComputerNameExA(int name, CHAR *buffer, DWORD *size) {
    (void)name;
    SIZE_T length = strlen(environment_value);
    if (length >= *size) { *size = (DWORD)(length + 1); return FALSE; }
    mem_cpy(buffer, environment_value, length + 1);
    *size = (DWORD)length;
    return TRUE;
}

Result instance_get_exact(const void *instance, const CHAR *key, PVOID output, SIZE_T expected_size) {
    (void)instance; (void)key;
    if (expected_size != sizeof(PACKED_KEY)) return RESULT_APP("wrong key size");
    mem_cpy(output, PACKED_KEY, sizeof(PACKED_KEY));
    return RESULT_OK;
}

int main(int argc, char **argv) {
    if (argc != 4) return 2;
    environment_value = argv[3];
    for (int i = 0; i < 16; i++) {
        unsigned int value = 0;
        if (sscanf(argv[2] + 2 * i, "%2x", &value) != 1) return 2;
        PACKED_KEY[i] = (BYTE)value;
    }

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

    FILE *destination = fopen(argv[1], "wb");
    if (destination == NULL) return 2;
    if (output_size != 0 && fwrite(output, 1, output_size, destination) != output_size) return 2;
    fclose(destination);
    free(input);
    return 0;
}
"""
    )
    executable = tmp_path / "aes_keyed_decoder"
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
        str(HASHING_SOURCE),
        "-o",
        str(executable),
    ]
    subprocess.run(command, check=True, capture_output=True, text=True)
    return executable


def test_c_and_python_derive_the_same_environment_keyed_aes_key(tmp_path):
    decoder = _build_decoder(tmp_path)
    stage = prepare_stage(Config(), require_reproducible=True)
    packed_key = stage.instance_values["pipeline.aes.key"]
    assert len(packed_key) == 16

    for size in (0, 1, 15, 16, 17, 255, 4096):
        original = bytes((index * 91 + 7) & 0xFF for index in range(size))
        artifact = tmp_path / "artifact.bin"
        artifact.write_bytes(stage.encode(original))

        result = subprocess.run(
            [str(decoder), str(artifact), packed_key.hex(), ENVIRONMENT_VALUE],
            capture_output=True,
            text=True,
        )
        assert result.returncode == 0, f"size {size}: {result.stderr}"
        assert artifact.read_bytes() == original, f"size {size}"
