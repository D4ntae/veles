#include "Windows.h"
#include "hook_context.h"
#include "instance.h"
#include "lib/cstdlib.h"
#include "lib/hooks.h"
#include "lib/iathooking.h"
#include "lib/log.h"
#include "lib/winapi.h"

#define COMMAND_LINE_INSTANCE_KEY "arsenal.command_line.value"
#define COMMAND_LINE_MAX_PATCHES 64

typedef struct {
    USHORT Length;
    USHORT MaximumLength;
    PCHAR Buffer;
} VelesAnsiString;

typedef struct {
    BYTE Reserved1[16];
    PVOID Reserved2[10];
    UNICODE_STRING ImagePathName;
    UNICODE_STRING CommandLine;
} VelesProcessParameters;

typedef LPWSTR(WINAPI *GetCommandLineWFn)(VOID);
typedef LPSTR(WINAPI *GetCommandLineAFn)(VOID);
typedef int(WINAPI *WideCharToMultiByteFn)(UINT, DWORD, LPCWCH, int, LPSTR, int, LPCCH, LPBOOL);
typedef PWSTR *(WINAPI *CommandLineToArgvWFn)(PCWSTR, int *);
typedef HLOCAL(WINAPI *LocalFreeFn)(HLOCAL);
typedef int(__cdecl *GetMainArgsFn)(int *, PCHAR **, PCHAR **, int, PVOID);
typedef int(__cdecl *GetWideMainArgsFn)(int *, PWCHAR **, PWCHAR **, int, PVOID);
typedef PCHAR *(__cdecl *GetAnsiCommandLinePointerFn)(VOID);
typedef PWCHAR *(__cdecl *GetWideCommandLinePointerFn)(VOID);

typedef struct {
    PVOID *slot;
    PVOID original;
    PVOID replacement;
} CommandLinePointerPatch;

typedef struct {
    BOOL active;
    PWCHAR wide;
    SIZE_T wide_bytes;
    PCHAR ansi;
    SIZE_T ansi_bytes;
    PUNICODE_STRING process_command_line;
    UNICODE_STRING original_process_command_line;
    PUNICODE_STRING kernel_wide;
    UNICODE_STRING original_kernel_wide;
    VelesAnsiString *kernel_ansi;
    VelesAnsiString original_kernel_ansi;
    CommandLinePointerPatch patches[COMMAND_LINE_MAX_PATCHES];
    SIZE_T patch_count;
    PWSTR *wide_argv;
    PCHAR *ansi_argv;
    int argc;
    LocalFreeFn local_free;
    IatHook get_command_line_w_hook;
    IatHook get_command_line_a_hook;
    IatHook get_main_args_hook;
    IatHook get_wide_main_args_hook;
} CommandLineState;

static CommandLineState command_line_state = {0};

static LPWSTR WINAPI replacement_GetCommandLineW(void) { return command_line_state.wide; }

static LPSTR WINAPI replacement_GetCommandLineA(void) { return command_line_state.ansi; }

static int __cdecl replacement___getmainargs(int *argc, PCHAR **argv, PCHAR **environment, int expand_wildcards, PVOID startup_info) {
    GetMainArgsFn original = (GetMainArgsFn)command_line_state.get_main_args_hook.original;
    int result = original ? original(argc, argv, environment, expand_wildcards, startup_info) : -1;
    if (result == 0 && argc && argv && command_line_state.ansi_argv) {
        *argc = command_line_state.argc;
        *argv = command_line_state.ansi_argv;
    }
    return result;
}

static int __cdecl replacement___wgetmainargs(int *argc, PWCHAR **argv, PWCHAR **environment, int expand_wildcards, PVOID startup_info) {
    GetWideMainArgsFn original = (GetWideMainArgsFn)command_line_state.get_wide_main_args_hook.original;
    int result = original ? original(argc, argv, environment, expand_wildcards, startup_info) : -1;
    if (result == 0 && argc && argv && command_line_state.wide_argv) {
        *argc = command_line_state.argc;
        *argv = command_line_state.wide_argv;
    }
    return result;
}

static Result write_protected(PVOID destination, const VOID *source, SIZE_T size) {
    if (!destination || !source || size == 0) return RESULT_APP("invalid command-line patch");

    PVOID region = destination;
    SIZE_T region_size = size;
    ULONG old_protection = 0;
    NTSTATUS status = NtProtectVirtualMemory(xGetCurrentProcess(), &region, &region_size, PAGE_READWRITE, &old_protection);
    if (status != 0) return RESULT_NTAPI(status, "NtProtectVirtualMemory");

    mem_cpy(destination, source, size);

    ULONG ignored = 0;
    status = NtProtectVirtualMemory(xGetCurrentProcess(), &region, &region_size, old_protection, &ignored);
    if (status != 0) return RESULT_NTAPI(status, "NtProtectVirtualMemory");
    return RESULT_OK;
}

static BOOL section_named(const IMAGE_SECTION_HEADER *section, const CHAR *name) {
    for (SIZE_T index = 0; index < IMAGE_SIZEOF_SHORT_NAME; index++) {
        CHAR expected = name[index];
        CHAR actual = (CHAR)section->Name[index];
        if (actual != expected) return FALSE;
        if (expected == '\0') return TRUE;
    }
    return name[IMAGE_SIZEOF_SHORT_NAME] == '\0';
}

static Result kernel_data_section(HMODULE module, PBYTE *data, PSIZE_T size) {
    if (!module || !data || !size) return RESULT_APP("invalid KernelBase image");

    PBYTE image = (PBYTE)module;
    PIMAGE_DOS_HEADER dos = (PIMAGE_DOS_HEADER)image;
    if (dos->e_magic != IMAGE_DOS_SIGNATURE || dos->e_lfanew < 0) return RESULT_APP("KernelBase has an invalid DOS header");

    PIMAGE_NT_HEADERS nt = (PIMAGE_NT_HEADERS)(image + dos->e_lfanew);
    if (nt->Signature != IMAGE_NT_SIGNATURE) return RESULT_APP("KernelBase has an invalid PE header");

    PIMAGE_SECTION_HEADER section = IMAGE_FIRST_SECTION(nt);
    for (WORD index = 0; index < nt->FileHeader.NumberOfSections; index++) {
        if (!section_named(&section[index], ".data")) continue;
        SIZE_T section_size = section[index].Misc.VirtualSize;
        if (section_size == 0) section_size = section[index].SizeOfRawData;
        if (section_size == 0 || section[index].VirtualAddress > nt->OptionalHeader.SizeOfImage || section_size > nt->OptionalHeader.SizeOfImage - section[index].VirtualAddress) {
            return RESULT_APP("KernelBase has an invalid data section");
        }
        *data = image + section[index].VirtualAddress;
        *size = section_size;
        return RESULT_OK;
    }
    return RESULT_APP("KernelBase has no data section");
}

static Result patch_process_command_line(PWCHAR wide) {
    PPEB peb = GetPEB();
    if (!peb || !peb->ProcessParameters) return RESULT_APP("could not access process parameters");

    VelesProcessParameters *parameters = (VelesProcessParameters *)peb->ProcessParameters;
    UNICODE_STRING replacement = {
        (USHORT)(command_line_state.wide_bytes - sizeof(WCHAR)),
        (USHORT)command_line_state.wide_bytes,
        wide,
    };
    command_line_state.process_command_line = &parameters->CommandLine;
    command_line_state.original_process_command_line = parameters->CommandLine;
    return write_protected(command_line_state.process_command_line, &replacement, sizeof(replacement));
}

static Result patch_kernel_command_lines(PWCHAR wide, PCHAR ansi) {
    HMODULE kernel32 = xGetModuleHandle("kernel32.dll");
    HMODULE kernelbase = xGetModuleHandle("kernelbase.dll");
    if (!kernel32 || !kernelbase) return RESULT_APP("could not find Kernel32 or KernelBase");

    GetCommandLineWFn get_wide = (GetCommandLineWFn)xGetProcAddress(kernel32, "GetCommandLineW");
    GetCommandLineAFn get_ansi = (GetCommandLineAFn)xGetProcAddress(kernel32, "GetCommandLineA");
    if (!get_wide || !get_ansi) return RESULT_APP("could not resolve command-line APIs");

    PBYTE data = NULL;
    SIZE_T data_size = 0;
    Result result = kernel_data_section(kernelbase, &data, &data_size);
    if (RESULT_FAILED(result)) return result;

    PWCHAR current_wide = get_wide();
    PCHAR current_ansi = get_ansi();
    UNICODE_STRING replacement_wide = {
        (USHORT)(command_line_state.wide_bytes - sizeof(WCHAR)),
        (USHORT)command_line_state.wide_bytes,
        wide,
    };
    VelesAnsiString replacement_ansi = {
        (USHORT)(command_line_state.ansi_bytes - sizeof(CHAR)),
        (USHORT)command_line_state.ansi_bytes,
        ansi,
    };

    for (SIZE_T offset = 0; offset + sizeof(UNICODE_STRING) <= data_size; offset += sizeof(PVOID)) {
        PUNICODE_STRING candidate = (PUNICODE_STRING)(data + offset);
        if (candidate->Buffer != current_wide || candidate->Length > candidate->MaximumLength) continue;
        command_line_state.kernel_wide = candidate;
        command_line_state.original_kernel_wide = *candidate;
        result = write_protected(candidate, &replacement_wide, sizeof(replacement_wide));
        if (RESULT_FAILED(result)) return result;
        break;
    }

    for (SIZE_T offset = 0; offset + sizeof(VelesAnsiString) <= data_size; offset += sizeof(PVOID)) {
        VelesAnsiString *candidate = (VelesAnsiString *)(data + offset);
        if (candidate->Buffer != current_ansi || candidate->Length > candidate->MaximumLength) continue;
        command_line_state.kernel_ansi = candidate;
        command_line_state.original_kernel_ansi = *candidate;
        result = write_protected(candidate, &replacement_ansi, sizeof(replacement_ansi));
        if (RESULT_FAILED(result)) return result;
        break;
    }

    if (!command_line_state.kernel_wide && !command_line_state.kernel_ansi) {
        DINFO("KernelBase command-line state was not located");
    }
    return RESULT_OK;
}

static Result add_pointer_patch(PVOID *slot, PVOID replacement) {
    if (!slot || !replacement || *slot == replacement) return RESULT_OK;
    for (SIZE_T index = 0; index < command_line_state.patch_count; index++) {
        if (command_line_state.patches[index].slot == slot) return RESULT_OK;
    }
    if (command_line_state.patch_count >= COMMAND_LINE_MAX_PATCHES) return RESULT_APP("command-line patch limit reached");

    CommandLinePointerPatch *patch = &command_line_state.patches[command_line_state.patch_count];
    patch->slot = slot;
    patch->original = *slot;
    patch->replacement = replacement;
    Result result = write_protected(slot, &replacement, sizeof(replacement));
    if (RESULT_FAILED(result)) {
        mem_set(patch, 0, sizeof(*patch));
        return result;
    }
    command_line_state.patch_count++;
    return RESULT_OK;
}

static Result patch_module_command_line(HMODULE module) {
    PVOID symbol = (PVOID)xGetProcAddress(module, "_acmdln");
    Result result = add_pointer_patch((PVOID *)symbol, command_line_state.ansi);
    if (RESULT_FAILED(result)) return result;

    symbol = (PVOID)xGetProcAddress(module, "__p__acmdln");
    if (symbol) {
        PCHAR *slot = ((GetAnsiCommandLinePointerFn)symbol)();
        result = add_pointer_patch((PVOID *)slot, command_line_state.ansi);
        if (RESULT_FAILED(result)) return result;
    }

    symbol = (PVOID)xGetProcAddress(module, "_wcmdln");
    result = add_pointer_patch((PVOID *)symbol, command_line_state.wide);
    if (RESULT_FAILED(result)) return result;

    symbol = (PVOID)xGetProcAddress(module, "__p__wcmdln");
    if (symbol) {
        PWCHAR *slot = ((GetWideCommandLinePointerFn)symbol)();
        result = add_pointer_patch((PVOID *)slot, command_line_state.wide);
        if (RESULT_FAILED(result)) return result;
    }
    return RESULT_OK;
}

static Result patch_loaded_crts(void) {
    PPEB peb = GetPEB();
    if (!peb || !peb->Ldr) return RESULT_APP("could not access loaded modules");

    PLIST_ENTRY head = &peb->Ldr->InMemoryOrderModuleList;
    for (PLIST_ENTRY link = head->Flink; link && link != head; link = link->Flink) {
        PLDR_DATA_TABLE_ENTRY entry = CONTAINING_RECORD(link, LDR_DATA_TABLE_ENTRY, InMemoryOrderLinks);
        if (!entry->DllBase) continue;
        Result result = patch_module_command_line((HMODULE)entry->DllBase);
        if (RESULT_FAILED(result)) return result;
    }
    return RESULT_OK;
}

static PVOID mapped_payload_base(const HookContext *ctx) {
    if (!ctx || !ctx->binary || !ctx->mapped_address || ctx->binary_length < sizeof(IMAGE_DOS_HEADER)) return NULL;

    PIMAGE_DOS_HEADER dos = (PIMAGE_DOS_HEADER)ctx->binary;
    if (dos->e_magic != IMAGE_DOS_SIGNATURE || dos->e_lfanew < 0 || (SIZE_T)dos->e_lfanew > ctx->binary_length - sizeof(IMAGE_NT_HEADERS)) return NULL;
    PIMAGE_NT_HEADERS nt = (PIMAGE_NT_HEADERS)(ctx->binary + dos->e_lfanew);
    if (nt->Signature != IMAGE_NT_SIGNATURE || nt->FileHeader.NumberOfSections == 0) return NULL;

    PIMAGE_SECTION_HEADER first = IMAGE_FIRST_SECTION(nt);
    return (PBYTE)ctx->mapped_address - first->VirtualAddress;
}

static BOOL install_iat_hook(HMODULE image, const CHAR *module, const CHAR *function, PVOID replacement, IatHook *hook) {
    Result result = iat_hook(image, module, function, replacement, hook);
    return !RESULT_FAILED(result);
}

static Result prepare_payload_command_line(const HookContext *ctx) {
    if (!command_line_state.active) return RESULT_APP("command-line adapter is not active");
    HMODULE image = (HMODULE)mapped_payload_base(ctx);
    if (!image) return RESULT_APP("could not determine mapped PE image base");

    SIZE_T installed = 0;
    if (install_iat_hook(image, "kernel32.dll", "GetCommandLineW", replacement_GetCommandLineW, &command_line_state.get_command_line_w_hook) || install_iat_hook(image, "kernelbase.dll", "GetCommandLineW", replacement_GetCommandLineW, &command_line_state.get_command_line_w_hook)) {
        installed++;
    }
    if (install_iat_hook(image, "kernel32.dll", "GetCommandLineA", replacement_GetCommandLineA, &command_line_state.get_command_line_a_hook) || install_iat_hook(image, "kernelbase.dll", "GetCommandLineA", replacement_GetCommandLineA, &command_line_state.get_command_line_a_hook)) {
        installed++;
    }
    if (install_iat_hook(image, "msvcrt.dll", "__getmainargs", replacement___getmainargs, &command_line_state.get_main_args_hook) || install_iat_hook(image, "ucrtbase.dll", "__getmainargs", replacement___getmainargs, &command_line_state.get_main_args_hook)) {
        installed++;
    }
    if (install_iat_hook(image, "msvcrt.dll", "__wgetmainargs", replacement___wgetmainargs, &command_line_state.get_wide_main_args_hook) || install_iat_hook(image, "ucrtbase.dll", "__wgetmainargs", replacement___wgetmainargs, &command_line_state.get_wide_main_args_hook)) {
        installed++;
    }

    DINFO("Installed %I64u payload command-line import hook(s)", (unsigned long long)installed);
    (void)installed;
    return RESULT_OK;
}

static Result build_argument_vectors(WideCharToMultiByteFn convert) {
    HMODULE shell32 = LoadLibraryA("shell32.dll");
    HMODULE kernel32 = xGetModuleHandle("kernel32.dll");
    CommandLineToArgvWFn parse = shell32 ? (CommandLineToArgvWFn)xGetProcAddress(shell32, "CommandLineToArgvW") : NULL;
    command_line_state.local_free = kernel32 ? (LocalFreeFn)xGetProcAddress(kernel32, "LocalFree") : NULL;
    if (!parse || !command_line_state.local_free) return RESULT_APP("could not resolve command-line parsing APIs");

    command_line_state.wide_argv = parse(command_line_state.wide, &command_line_state.argc);
    if (!command_line_state.wide_argv || command_line_state.argc < 1) return RESULT_WINAPI("CommandLineToArgvW");

    SIZE_T pointer_count = (SIZE_T)command_line_state.argc + 1;
    command_line_state.ansi_argv = (PCHAR *)HeapAlloc(GetProcessHeap(), HEAP_ZERO_MEMORY, pointer_count * sizeof(PCHAR));
    if (!command_line_state.ansi_argv) return RESULT_APP("failed to allocate ANSI argument vector");

    for (int index = 0; index < command_line_state.argc; index++) {
        int size = convert(CP_ACP, 0, command_line_state.wide_argv[index], -1, NULL, 0, NULL, NULL);
        if (size <= 0) return RESULT_WINAPI("WideCharToMultiByte");
        command_line_state.ansi_argv[index] = (PCHAR)HeapAlloc(GetProcessHeap(), HEAP_ZERO_MEMORY, (SIZE_T)size);
        if (!command_line_state.ansi_argv[index]) return RESULT_APP("failed to allocate ANSI argument");
        if (convert(CP_ACP, 0, command_line_state.wide_argv[index], -1, command_line_state.ansi_argv[index], size, NULL, NULL) == 0) {
            return RESULT_WINAPI("WideCharToMultiByte");
        }
    }
    return RESULT_OK;
}

static void command_line_clear_buffers(void) {
    if (command_line_state.ansi_argv) {
        for (int index = 0; index < command_line_state.argc; index++) {
            if (command_line_state.ansi_argv[index]) {
                SIZE_T size = (SIZE_T)StringLengthA(command_line_state.ansi_argv[index]) + 1;
                mem_set(command_line_state.ansi_argv[index], 0, size);
                HeapFree(GetProcessHeap(), 0, command_line_state.ansi_argv[index]);
            }
        }
        HeapFree(GetProcessHeap(), 0, command_line_state.ansi_argv);
    }
    if (command_line_state.wide_argv && command_line_state.local_free) {
        command_line_state.local_free(command_line_state.wide_argv);
    }
    command_line_state.ansi_argv = NULL;
    command_line_state.wide_argv = NULL;
    command_line_state.argc = 0;
    command_line_state.local_free = NULL;

    if (command_line_state.ansi) {
        mem_set(command_line_state.ansi, 0, command_line_state.ansi_bytes);
        HeapFree(GetProcessHeap(), 0, command_line_state.ansi);
    }
    if (command_line_state.wide) {
        mem_set(command_line_state.wide, 0, command_line_state.wide_bytes);
        HeapFree(GetProcessHeap(), 0, command_line_state.wide);
    }
    command_line_state.ansi = NULL;
    command_line_state.ansi_bytes = 0;
    command_line_state.wide = NULL;
    command_line_state.wide_bytes = 0;
}

static Result command_line_restore(void) {
    Result first_error = RESULT_OK;
    IatHook *iat_hooks[] = {
        &command_line_state.get_wide_main_args_hook,
        &command_line_state.get_main_args_hook,
        &command_line_state.get_command_line_a_hook,
        &command_line_state.get_command_line_w_hook,
    };
    for (SIZE_T index = 0; index < sizeof(iat_hooks) / sizeof(iat_hooks[0]); index++) {
        Result result = iat_unhook(iat_hooks[index]);
        if (RESULT_FAILED(result) && !RESULT_FAILED(first_error)) first_error = result;
    }

    for (SIZE_T index = command_line_state.patch_count; index > 0; index--) {
        CommandLinePointerPatch *patch = &command_line_state.patches[index - 1];
        if (patch->slot && *patch->slot == patch->replacement) {
            Result result = write_protected(patch->slot, &patch->original, sizeof(patch->original));
            if (RESULT_FAILED(result) && !RESULT_FAILED(first_error)) first_error = result;
        }
    }

    if (command_line_state.kernel_ansi && command_line_state.kernel_ansi->Buffer == command_line_state.ansi) {
        Result result = write_protected(command_line_state.kernel_ansi, &command_line_state.original_kernel_ansi, sizeof(command_line_state.original_kernel_ansi));
        if (RESULT_FAILED(result) && !RESULT_FAILED(first_error)) first_error = result;
    }
    if (command_line_state.kernel_wide && command_line_state.kernel_wide->Buffer == command_line_state.wide) {
        Result result = write_protected(command_line_state.kernel_wide, &command_line_state.original_kernel_wide, sizeof(command_line_state.original_kernel_wide));
        if (RESULT_FAILED(result) && !RESULT_FAILED(first_error)) first_error = result;
    }
    if (command_line_state.process_command_line && command_line_state.process_command_line->Buffer == command_line_state.wide) {
        Result result = write_protected(command_line_state.process_command_line, &command_line_state.original_process_command_line, sizeof(command_line_state.original_process_command_line));
        if (RESULT_FAILED(result) && !RESULT_FAILED(first_error)) first_error = result;
    }

    command_line_clear_buffers();
    mem_set(&command_line_state, 0, sizeof(command_line_state));
    return first_error;
}

static Result command_line_activate(PInstance instance) {
    if (command_line_state.active) return RESULT_APP("command-line adapter is already active");

    SIZE_T value_size = 0;
    Result result = instance_get_size(instance, COMMAND_LINE_INSTANCE_KEY, &value_size);
    if (RESULT_FAILED(result)) return result;
    if (value_size < sizeof(WCHAR) || value_size > 65534 || value_size % sizeof(WCHAR) != 0) {
        return RESULT_APP("configured command line has an invalid size");
    }

    command_line_state.wide = (PWCHAR)HeapAlloc(GetProcessHeap(), HEAP_ZERO_MEMORY, value_size);
    if (!command_line_state.wide) return RESULT_APP("failed to allocate wide command line");
    command_line_state.wide_bytes = value_size;

    result = instance_get_exact(instance, COMMAND_LINE_INSTANCE_KEY, command_line_state.wide, value_size);
    if (RESULT_FAILED(result)) goto cleanup;
    SIZE_T character_count = value_size / sizeof(WCHAR);
    if (command_line_state.wide[character_count - 1] != L'\0') {
        result = RESULT_APP("configured command line is not terminated");
        goto cleanup;
    }
    for (SIZE_T index = 0; index + 1 < character_count; index++) {
        if (command_line_state.wide[index] == L'\0') {
            result = RESULT_APP("configured command line contains an embedded terminator");
            goto cleanup;
        }
    }

    HMODULE kernel32 = xGetModuleHandle("kernel32.dll");
    WideCharToMultiByteFn convert = kernel32 ? (WideCharToMultiByteFn)xGetProcAddress(kernel32, "WideCharToMultiByte") : NULL;
    if (!convert) {
        result = RESULT_APP("could not resolve WideCharToMultiByte");
        goto cleanup;
    }
    int ansi_size = convert(CP_ACP, 0, command_line_state.wide, -1, NULL, 0, NULL, NULL);
    if (ansi_size <= 0 || ansi_size > 65534) {
        result = RESULT_WINAPI("WideCharToMultiByte");
        goto cleanup;
    }
    command_line_state.ansi = (PCHAR)HeapAlloc(GetProcessHeap(), HEAP_ZERO_MEMORY, (SIZE_T)ansi_size);
    if (!command_line_state.ansi) {
        result = RESULT_APP("failed to allocate ANSI command line");
        goto cleanup;
    }
    command_line_state.ansi_bytes = (SIZE_T)ansi_size;
    if (convert(CP_ACP, 0, command_line_state.wide, -1, command_line_state.ansi, ansi_size, NULL, NULL) == 0) {
        result = RESULT_WINAPI("WideCharToMultiByte");
        goto cleanup;
    }
    result = build_argument_vectors(convert);
    if (RESULT_FAILED(result)) goto cleanup;

    result = patch_process_command_line(command_line_state.wide);
    if (RESULT_FAILED(result)) goto cleanup;
    result = patch_loaded_crts();
    if (RESULT_FAILED(result)) goto cleanup;
    result = patch_kernel_command_lines(command_line_state.wide, command_line_state.ansi);
    if (RESULT_FAILED(result)) goto cleanup;
    if (!command_line_state.process_command_line && command_line_state.patch_count == 0 && !command_line_state.kernel_wide && !command_line_state.kernel_ansi) {
        result = RESULT_APP("no compatible command-line state was found");
        goto cleanup;
    }

    command_line_state.active = TRUE;
    DINFO("Configured payload command line activated");
    return RESULT_OK;

cleanup:
    command_line_restore();
    return result;
}

Result command_line_after_process_hook(const HookContext *ctx) {
    Result result = command_line_activate(ctx->instance);
    if (RESULT_FAILED(result)) return result;

    result = prepare_payload_command_line(ctx);
    if (RESULT_FAILED(result)) command_line_restore();
    return result;
}

Result command_line_restore_hook(const HookContext *ctx) {
    (void)ctx;
    Result result = command_line_restore();
    if (!RESULT_FAILED(result)) DINFO("Configured payload command line restored");
    return result;
}
