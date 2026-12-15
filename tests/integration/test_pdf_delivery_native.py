from __future__ import annotations

import os
import shutil
import struct
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[2]
SOURCE = ROOT / "plugins/delivery/pdf/src/pdf.c"
PDF_MARKER = b"%%CLOAKPDF%%"


def _compiler() -> str:
    compiler = shutil.which("clang") or shutil.which("gcc") or shutil.which("cc")
    if compiler is None:
        pytest.skip("a host C compiler is required for the native PDF delivery test")
    return compiler


def _write_shims(root: Path) -> None:
    (root / "delivery").mkdir(parents=True)
    (root / "lib").mkdir()
    (root / "Windows.h").write_text(
        """#pragma once
#include <stddef.h>
#include <stdint.h>
typedef uint8_t BYTE;
typedef BYTE *PBYTE;
typedef char CHAR;
typedef void *PVOID;
typedef void *HANDLE;
typedef size_t SIZE_T;
typedef uint32_t DWORD;
typedef int BOOL;
typedef long long LONGLONG;
typedef unsigned long long ULONGLONG;
typedef struct { long long QuadPart; } LARGE_INTEGER;
#define IN
#define OUT
#define TRUE 1
#define FALSE 0
#define INVALID_HANDLE_VALUE ((HANDLE)(intptr_t)-1)
#define GENERIC_READ 0
#define FILE_SHARE_READ 0
#define OPEN_EXISTING 0
#define FILE_ATTRIBUTE_NORMAL 0
#define HEAP_ZERO_MEMORY 8
#define MAXDWORD UINT32_MAX
HANDLE CreateFileA(const CHAR *, DWORD, DWORD, PVOID, DWORD, DWORD, HANDLE);
BOOL GetFileSizeEx(HANDLE, LARGE_INTEGER *);
HANDLE GetProcessHeap(void);
PVOID HeapAlloc(HANDLE, DWORD, SIZE_T);
BOOL HeapFree(HANDLE, DWORD, PVOID);
BOOL ReadFile(HANDLE, PVOID, DWORD, DWORD *, PVOID);
BOOL CloseHandle(HANDLE);
PVOID RtlSecureZeroMemory(PVOID, SIZE_T);
"""
    )
    (root / "loader_types.h").write_text(
        """#pragma once
#include <Windows.h>
typedef void *PInstance;
typedef struct { unsigned char category; unsigned long code; const char *message; } Result;
#define STATUS_OK 0
#define STATUS_APP 3
#define RESULT_OK ((Result){STATUS_OK, 0, NULL})
#define RESULT_APP(text) ((Result){STATUS_APP, 0, (text)})
#define RESULT_WINAPI(name) RESULT_APP(name)
#define RESULT_FAILED(result) ((result).category != STATUS_OK)
"""
    )
    (root / "delivery/pdf.h").write_text(
        """#pragma once
#include <loader_types.h>
#define DELIVERY_PDF_SIZE 260
#define DELIVERY_PDF_KEY "delivery.pdf.path"
Result fetch_impl(PInstance, PBYTE *, SIZE_T *);
void delivery_cleanup(PInstance, PBYTE, SIZE_T);
"""
    )
    (root / "instance.h").write_text(
        """#pragma once
#include <loader_types.h>
Result instance_get_exact(const void *, const CHAR *, PVOID, SIZE_T);
"""
    )
    (root / "lib/cstdlib.h").write_text(
        """#pragma once
#include <Windows.h>
void *mem_cpy(void *, const void *, SIZE_T);
"""
    )
    (root / "lib/log.h").write_text(
        """#pragma once
void test_log(const char *, ...);
#define DSUCC(...) test_log(__VA_ARGS__)
#define DINFO(...) test_log(__VA_ARGS__)
"""
    )


def _build_fetcher(tmp_path: Path) -> Path:
    shim = tmp_path / "shim"
    _write_shims(shim)
    harness = tmp_path / "harness.c"
    harness.write_text(
        """#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <Windows.h>
#include <delivery/pdf.h>

static const char *test_path;

void test_log(const char *format, ...) { (void)format; }
void *mem_cpy(void *dst, const void *src, SIZE_T size) { return memcpy(dst, src, size); }
HANDLE GetProcessHeap(void) { return (HANDLE)(uintptr_t)1; }
PVOID HeapAlloc(HANDLE heap, DWORD flags, SIZE_T size) {
    (void)heap;
    return flags & HEAP_ZERO_MEMORY ? calloc(1, size) : malloc(size);
}
BOOL HeapFree(HANDLE heap, DWORD flags, PVOID memory) {
    (void)heap; (void)flags; free(memory); return TRUE;
}
PVOID RtlSecureZeroMemory(PVOID memory, SIZE_T size) {
    volatile BYTE *out = (volatile BYTE *)memory;
    while (size--) *out++ = 0;
    return memory;
}
HANDLE CreateFileA(const CHAR *path, DWORD access, DWORD sharing, PVOID security,
                   DWORD creation, DWORD attributes, HANDLE template_file) {
    (void)access; (void)sharing; (void)security; (void)creation;
    (void)attributes; (void)template_file;
    FILE *file = fopen(path, "rb");
    return file == NULL ? INVALID_HANDLE_VALUE : (HANDLE)file;
}
BOOL GetFileSizeEx(HANDLE handle, LARGE_INTEGER *size) {
    FILE *file = (FILE *)handle;
    if (fseek(file, 0, SEEK_END) != 0) return FALSE;
    long length = ftell(file);
    if (length < 0 || fseek(file, 0, SEEK_SET) != 0) return FALSE;
    size->QuadPart = length;
    return TRUE;
}
BOOL ReadFile(HANDLE handle, PVOID output, DWORD size, DWORD *read, PVOID overlapped) {
    (void)overlapped;
    *read = (DWORD)fread(output, 1, size, (FILE *)handle);
    return *read == size;
}
BOOL CloseHandle(HANDLE handle) { return fclose((FILE *)handle) == 0; }
Result instance_get_exact(const void *instance, const CHAR *key, PVOID output, SIZE_T size) {
    (void)instance; (void)key;
    size_t length = strlen(test_path);
    if (length >= size) return RESULT_APP("path is too long");
    memset(output, 0, size);
    memcpy(output, test_path, length);
    return RESULT_OK;
}
int main(int argc, char **argv) {
    if (argc != 3) return 2;
    test_path = argv[1];
    const char *hex = argv[2];
    size_t expected_len = strlen(hex) / 2;
    BYTE *expected = (BYTE *)malloc(expected_len == 0 ? 1 : expected_len);
    if (expected == NULL) return 2;
    for (size_t i = 0; i < expected_len; i++) {
        unsigned int value = 0;
        if (sscanf(hex + 2 * i, "%2x", &value) != 1) return 2;
        expected[i] = (BYTE)value;
    }

    PBYTE payload = NULL;
    SIZE_T size = 0;
    Result result = fetch_impl((PInstance)1, &payload, &size);
    if (RESULT_FAILED(result)) return 1;
    int valid = size == expected_len;
    for (size_t i = 0; valid && i < expected_len; i++) {
        if (payload[i] != expected[i]) valid = 0;
    }
    delivery_cleanup((PInstance)1, payload, size);
    free(expected);
    return valid ? 0 : 1;
}
"""
    )
    executable = tmp_path / "pdf_fetcher"
    command = [
        _compiler(),
        "-std=c11",
        "-O1",
        "-g",
        "-Wall",
        "-Wextra",
        "-Werror",
        "-fsanitize=address,undefined",
        "-fno-omit-frame-pointer",
        f"-I{shim}",
        str(harness),
        str(SOURCE),
        "-o",
        str(executable),
    ]
    result = subprocess.run(command, capture_output=True, text=True)
    if result.returncode != 0 and "fsanitize" in result.stderr:
        pytest.skip("the host compiler does not support address/undefined sanitizers")
    assert result.returncode == 0, result.stderr
    return executable


def test_pdf_delivery_extracts_payloads_without_out_of_bounds_access(tmp_path):
    executable = _build_fetcher(tmp_path)
    environment = os.environ.copy()
    environment["ASAN_OPTIONS"] = "detect_leaks=0:halt_on_error=1"

    # A one-byte payload previously triggered a heap-buffer-overflow read in
    # the DINFO diagnostic, which read a second byte past the allocation.
    for index, payload in enumerate((b"A", b"A" * 512)):
        artifact = tmp_path / f"payload-{index}.pdf"
        artifact.write_bytes(
            b"%PDF-1.4\nfixture\n"
            + payload
            + PDF_MARKER
            + struct.pack("<I", len(payload))
        )
        result = subprocess.run(
            [str(executable), str(artifact), payload.hex()],
            capture_output=True,
            text=True,
            env=environment,
        )
        assert result.returncode == 0, f"case {index}: {result.stderr}"
