#pragma once
#include "windows.h"
#include "lib/result.h"

Result validate_pe_headers(PBYTE binary, SIZE_T bin_len, PIMAGE_NT_HEADERS *nt_headers);
Result allocate_image_memory(PIMAGE_NT_HEADERS nt_headers, PVOID *base_address);
Result map_sections(PBYTE binary, PVOID base_address, PIMAGE_NT_HEADERS nt_headers);
Result process_relocations(PVOID base_address, PIMAGE_NT_HEADERS nt_headers);
Result resolve_imports(PVOID base_address, PIMAGE_NT_HEADERS nt_headers);
Result process_tls_callbacks(PVOID base_address, PIMAGE_NT_HEADERS nt_headers);
Result set_section_permissions(PVOID base_address, PIMAGE_NT_HEADERS nt_headers);
Result erase_pe_headers(PVOID base_address, SIZE_T headers_size);
