#include "Windows.h"
#include "process.h"
#include "lib/hooks.h"
#include "lib/log.h"
#include "lib/winapi.h"
#include "../include/processor/peloading.h"

static void process_cleanup(PVOID base_address, Result r) {
    if (RESULT_FAILED(r) && base_address) {
        SIZE_T sz = 0;
        NtFreeVirtualMemory(xGetCurrentProcess(), &base_address, &sz, MEM_RELEASE);
    }
}

Result process_impl(PInstance inst, PBYTE binary, SIZE_T bin_len, PBYTE *entry_point, PVOID *mapped_address, SIZE_T *mapped_length) {
    Result r;
    PVOID base_address = NULL;
    PIMAGE_NT_HEADERS nt_headers = NULL;

    DINFO("Processing PE (%I64u bytes)", (unsigned long long)bin_len);

    r = validate_pe_headers(binary, bin_len, &nt_headers);
    if (RESULT_FAILED(r)) goto cleanup;

    r = allocate_image_memory(nt_headers, &base_address);
    if (RESULT_FAILED(r)) goto cleanup;

    r = map_sections(binary, base_address, nt_headers);
    if (RESULT_FAILED(r)) goto cleanup;

    r = process_relocations(base_address, nt_headers);
    if (RESULT_FAILED(r)) goto cleanup;

    r = resolve_imports(base_address, nt_headers);
    if (RESULT_FAILED(r)) goto cleanup;

    r = set_section_permissions(base_address, nt_headers);
    if (RESULT_FAILED(r)) goto cleanup;

    r = process_tls_callbacks(base_address, nt_headers);
    if (RESULT_FAILED(r)) goto cleanup;

#ifdef PE_USE_EXPORT
    *entry_point = (PBYTE)xGetProcAddress((HMODULE)base_address, PE_EXPORT_NAME);
    if (*entry_point == NULL) {
        r = RESULT_APP("failed to resolve the configured PE export");
        goto cleanup;
    }
    DSUCC("PE loaded. Export %s: 0x%p", PE_EXPORT_NAME, *entry_point);
#else
    *entry_point = (PBYTE)base_address + nt_headers->OptionalHeader.AddressOfEntryPoint;
    DSUCC("PE loaded. Entry: 0x%p", *entry_point);
#endif
    PIMAGE_SECTION_HEADER section = IMAGE_FIRST_SECTION(nt_headers);
    *mapped_address = (PBYTE)base_address + section[0].VirtualAddress;
    *mapped_length = section[0].SizeOfRawData;

    r = RESULT_OK;

cleanup:
    process_cleanup(base_address, r);
    return r;
}
