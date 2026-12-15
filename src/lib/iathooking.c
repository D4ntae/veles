#include <windows.h>

#include "lib/cstdlib.h"
#include "lib/hashing.h"
#include "lib/hooks.h"
#include "lib/iathooking.h"
#include "lib/log.h"

static BOOL image_range_valid(SIZE_T image_size, DWORD rva, SIZE_T length) { return (SIZE_T)rva <= image_size && length <= image_size - (SIZE_T)rva; }

static BOOL image_string_valid(const BYTE *image, SIZE_T image_size, DWORD rva) {
    if (!image_range_valid(image_size, rva, 1)) return FALSE;

    for (SIZE_T offset = rva; offset < image_size; offset++) {
        if (image[offset] == '\0') return TRUE;
    }
    return FALSE;
}

static Result find_iat_slot(HMODULE module, unsigned long long module_hash, unsigned long long function_hash, PVOID **slot_out) {
    if (module == NULL || slot_out == NULL) return RESULT_APP("invalid IAT lookup parameters");

    BYTE *image = (BYTE *)module;
    PIMAGE_DOS_HEADER dos = (PIMAGE_DOS_HEADER)image;
    if (dos->e_magic != IMAGE_DOS_SIGNATURE || dos->e_lfanew < 0) return RESULT_APP("module has an invalid DOS header");

    PIMAGE_NT_HEADERS64 nt = (PIMAGE_NT_HEADERS64)(image + dos->e_lfanew);
    if (nt->Signature != IMAGE_NT_SIGNATURE || nt->OptionalHeader.Magic != IMAGE_NT_OPTIONAL_HDR64_MAGIC) {
        return RESULT_APP("module has an invalid PE header");
    }

    SIZE_T image_size = nt->OptionalHeader.SizeOfImage;
    IMAGE_DATA_DIRECTORY imports = nt->OptionalHeader.DataDirectory[IMAGE_DIRECTORY_ENTRY_IMPORT];
    if (imports.VirtualAddress == 0 || imports.Size < sizeof(IMAGE_IMPORT_DESCRIPTOR) || !image_range_valid(image_size, imports.VirtualAddress, imports.Size)) {
        return RESULT_APP("module has no valid import directory");
    }

    PIMAGE_IMPORT_DESCRIPTOR descriptors = (PIMAGE_IMPORT_DESCRIPTOR)(image + imports.VirtualAddress);
    SIZE_T descriptor_count = imports.Size / sizeof(IMAGE_IMPORT_DESCRIPTOR);
    BOOL terminated = FALSE;

    for (SIZE_T descriptor_index = 0; descriptor_index < descriptor_count; descriptor_index++) {
        PIMAGE_IMPORT_DESCRIPTOR descriptor = &descriptors[descriptor_index];
        if (descriptor->Name == 0 && descriptor->FirstThunk == 0) {
            terminated = TRUE;
            break;
        }
        if (!image_string_valid(image, image_size, descriptor->Name)) return RESULT_APP("module has an invalid import name");

        const char *import_module = (const char *)(image + descriptor->Name);
        if (djb2A(import_module) != module_hash) continue;

        DWORD lookup_rva = descriptor->OriginalFirstThunk != 0 ? descriptor->OriginalFirstThunk : descriptor->FirstThunk;
        if (!image_range_valid(image_size, lookup_rva, sizeof(IMAGE_THUNK_DATA64)) || !image_range_valid(image_size, descriptor->FirstThunk, sizeof(IMAGE_THUNK_DATA64))) {
            return RESULT_APP("module has an invalid import thunk");
        }

        PIMAGE_THUNK_DATA64 lookup = (PIMAGE_THUNK_DATA64)(image + lookup_rva);
        PIMAGE_THUNK_DATA64 target = (PIMAGE_THUNK_DATA64)(image + descriptor->FirstThunk);
        SIZE_T lookup_count = (image_size - lookup_rva) / sizeof(*lookup);
        SIZE_T target_count = (image_size - descriptor->FirstThunk) / sizeof(*target);
        SIZE_T thunk_count = lookup_count < target_count ? lookup_count : target_count;

        for (SIZE_T thunk_index = 0; thunk_index < thunk_count; thunk_index++) {
            if (lookup[thunk_index].u1.AddressOfData == 0) break;
            if (IMAGE_SNAP_BY_ORDINAL64(lookup[thunk_index].u1.Ordinal)) continue;

            DWORD name_rva = (DWORD)lookup[thunk_index].u1.AddressOfData;
            if (!image_range_valid(image_size, name_rva, sizeof(IMAGE_IMPORT_BY_NAME))) return RESULT_APP("module has an invalid import entry");

            DWORD function_name_rva = name_rva + FIELD_OFFSET(IMAGE_IMPORT_BY_NAME, Name);
            if (function_name_rva < name_rva || !image_string_valid(image, image_size, function_name_rva)) {
                return RESULT_APP("module has an invalid imported function name");
            }

            PIMAGE_IMPORT_BY_NAME import = (PIMAGE_IMPORT_BY_NAME)(image + name_rva);
            if (djb2A(import->Name) == function_hash) {
                *slot_out = (PVOID *)&target[thunk_index].u1.Function;
                return RESULT_OK;
            }
        }

        return RESULT_APP("function was not found in the module import table");
    }

    if (!terminated) return RESULT_APP("module import directory is not terminated");
    return RESULT_APP("module was not found in the import table");
}

static NTSTATUS protect_slot(PVOID *slot, ULONG protection, PULONG old_protection) {
    PVOID address = slot;
    SIZE_T size = sizeof(*slot);
    return NtProtectVirtualMemory((HANDLE)(LONG_PTR)-1, &address, &size, protection, old_protection);
}

Result iat_hook_by_hash(HMODULE module, unsigned long long module_hash, unsigned long long function_hash, PVOID replacement, IatHook *hook) {
    if (replacement == NULL || hook == NULL || hook->active) return RESULT_APP("invalid IAT hook parameters");

    PVOID *slot = NULL;
    Result result = find_iat_slot(module, module_hash, function_hash, &slot);
    DINFO("IAT slot: %p", slot);
    if (RESULT_FAILED(result)) return result;

    ULONG old_protection = 0;
    NTSTATUS status = protect_slot(slot, PAGE_READWRITE, &old_protection);
    if (status != 0) return RESULT_NTAPI(status, "NtProtectVirtualMemory");

    PVOID original = *slot;
    *slot = replacement;

    ULONG ignored = 0;
    status = protect_slot(slot, old_protection, &ignored);
    if (status != 0) {
        *slot = original;
        protect_slot(slot, old_protection, &ignored);
        return RESULT_NTAPI(status, "NtProtectVirtualMemory");
    }

    hook->slot = slot;
    hook->original = original;
    hook->replacement = replacement;
    hook->active = TRUE;

    return RESULT_OK;
}

Result iat_hook(HMODULE module, const char *module_name, const char *function_name, PVOID replacement, IatHook *hook) {
    if (module_name == NULL || function_name == NULL) return RESULT_APP("invalid IAT hook names");
    return iat_hook_by_hash(module, djb2A(module_name), djb2A(function_name), replacement, hook);
}

Result iat_unhook(IatHook *hook) {
    if (hook == NULL) return RESULT_APP("invalid IAT hook handle");
    if (!hook->active) return RESULT_OK;

    ULONG old_protection = 0;
    NTSTATUS status = protect_slot(hook->slot, PAGE_READWRITE, &old_protection);
    if (status != 0) return RESULT_NTAPI(status, "NtProtectVirtualMemory");

    *hook->slot = hook->original;

    ULONG ignored = 0;
    status = protect_slot(hook->slot, old_protection, &ignored);
    if (status != 0) {
        *hook->slot = hook->replacement;
        protect_slot(hook->slot, old_protection, &ignored);
        return RESULT_NTAPI(status, "NtProtectVirtualMemory");
    }

    mem_set(hook, 0, sizeof(*hook));
    return RESULT_OK;
}
