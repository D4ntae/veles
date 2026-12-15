#include "lib/structs.h"
#include "lib/winapi.h"
#include "lib/hashing.h"

static BOOL RvaRangeValid(DWORD rva, SIZE_T size, DWORD imageSize) { return rva != 0 && (SIZE_T)rva <= imageSize && size <= (SIZE_T)imageSize - rva; }

static BOOL RvaArrayValid(DWORD rva, DWORD count, SIZE_T itemSize, DWORD imageSize) {
    if (count == 0) return TRUE;
    if (!RvaRangeValid(rva, 1, imageSize)) return FALSE;
    return (SIZE_T)count <= ((SIZE_T)imageSize - rva) / itemSize;
}

static BOOL GetExportView(HMODULE hModule, EXPORT_VIEW *view) {
    if (hModule == NULL || view == NULL) return FALSE;

    ULONG_PTR base = (ULONG_PTR)hModule;
    PIMAGE_DOS_HEADER dosHeader = (PIMAGE_DOS_HEADER)base;
    if (dosHeader->e_magic != IMAGE_DOS_SIGNATURE || dosHeader->e_lfanew < (LONG)sizeof(IMAGE_DOS_HEADER)) return FALSE;

#ifdef _WIN64
    PIMAGE_NT_HEADERS64 ntHeader = (PIMAGE_NT_HEADERS64)(base + dosHeader->e_lfanew);
    if (ntHeader->Signature != IMAGE_NT_SIGNATURE || ntHeader->OptionalHeader.Magic != IMAGE_NT_OPTIONAL_HDR64_MAGIC) return FALSE;
#else
    PIMAGE_NT_HEADERS32 ntHeader = (PIMAGE_NT_HEADERS32)(base + dosHeader->e_lfanew);
    if (ntHeader->Signature != IMAGE_NT_SIGNATURE || ntHeader->OptionalHeader.Magic != IMAGE_NT_OPTIONAL_HDR32_MAGIC) return FALSE;
#endif

    DWORD imageSize = ntHeader->OptionalHeader.SizeOfImage;
    if (imageSize == 0 || (SIZE_T)dosHeader->e_lfanew > imageSize || sizeof(*ntHeader) > (SIZE_T)imageSize - dosHeader->e_lfanew) return FALSE;
    if (ntHeader->OptionalHeader.NumberOfRvaAndSizes <= IMAGE_DIRECTORY_ENTRY_EXPORT) return FALSE;

    IMAGE_DATA_DIRECTORY exportData = ntHeader->OptionalHeader.DataDirectory[IMAGE_DIRECTORY_ENTRY_EXPORT];
    if (exportData.Size < sizeof(IMAGE_EXPORT_DIRECTORY) || !RvaRangeValid(exportData.VirtualAddress, exportData.Size, imageSize)) return FALSE;

    PIMAGE_EXPORT_DIRECTORY directory = (PIMAGE_EXPORT_DIRECTORY)(base + exportData.VirtualAddress);
    if (!RvaArrayValid(directory->AddressOfFunctions, directory->NumberOfFunctions, sizeof(DWORD), imageSize) || !RvaArrayValid(directory->AddressOfNames, directory->NumberOfNames, sizeof(DWORD), imageSize) || !RvaArrayValid(directory->AddressOfNameOrdinals, directory->NumberOfNames, sizeof(WORD), imageSize)) {
        return FALSE;
    }

    view->base = base;
    view->imageSize = imageSize;
    view->exportRva = exportData.VirtualAddress;
    view->exportSize = exportData.Size;
    view->directory = directory;
    view->functions = directory->NumberOfFunctions == 0 ? NULL : (DWORD *)(base + directory->AddressOfFunctions);
    view->names = directory->NumberOfNames == 0 ? NULL : (DWORD *)(base + directory->AddressOfNames);
    view->nameOrdinals = directory->NumberOfNames == 0 ? NULL : (WORD *)(base + directory->AddressOfNameOrdinals);
    return TRUE;
}

static BOOL HashExportName(const EXPORT_VIEW *view, DWORD rva, unsigned long long *hash) {
    if (!RvaRangeValid(rva, 1, view->imageSize)) return FALSE;

    const char *name = (const char *)(view->base + rva);
    SIZE_T remaining = (SIZE_T)view->imageSize - rva;

    for (SIZE_T i = 0; i < remaining; i++) {
        if (name[i] == '\0') {
            *hash = djb2A(name);
            return TRUE;
        }
    }
    return FALSE;
}

static BOOL IsForwardedExport(const EXPORT_VIEW *view, DWORD rva) { return rva >= view->exportRva && rva - view->exportRva < view->exportSize; }

static BOOL RvaStringValid(const EXPORT_VIEW *view, DWORD rva) {
    if (!RvaRangeValid(rva, 1, view->imageSize)) return FALSE;

    const char *str = (const char *)(view->base + rva);
    SIZE_T remaining = (SIZE_T)view->imageSize - rva;
    for (SIZE_T i = 0; i < remaining; i++) {
        if (str[i] == '\0') return TRUE;
    }
    return FALSE;
}

/*
 * _LoadLibraryW
 *
 * Use: Load DLL into Process Memory
 * Parameters: WCHAR string with DLL Path
 * Return: HMODULE for DLL base
 */
HMODULE _LoadLibraryW(const WCHAR *dllName) {
    typedef HMODULE(WINAPI * LOAD_LIBRARY_W)(LPCWSTR);

    if (dllName == NULL) return NULL;
    LOAD_LIBRARY_W loadLibraryW = (LOAD_LIBRARY_W)xGetProcAddressByHash(xGetModuleHandleByHash(KERNEL32_HASH), LOADLIBRARYW_HASH);
    return loadLibraryW == NULL ? NULL : loadLibraryW(dllName);
}

static unsigned long long HashModuleName(const UNICODE_STRING *name) {
    if (name == NULL || name->Buffer == NULL || name->Length % sizeof(WCHAR) != 0) return 0;

    unsigned long long hash = 0x1337;
    USHORT length = name->Length / sizeof(WCHAR);
    for (USHORT i = 0; i < length; i++) {
        int ch = (char)name->Buffer[i];
        if (ch >= 'A' && ch <= 'Z') ch += 32;
        hash = ((hash << 5) + hash) + ch;
    }
    return hash;
}

HMODULE xGetModuleHandleByHash(unsigned long long hash) {
    PPEB peb = GetPEB();
    if (peb == NULL || peb->Ldr == NULL) return NULL;

    PLIST_ENTRY head = &peb->Ldr->InMemoryOrderModuleList;
    for (PLIST_ENTRY link = head->Flink; link != head; link = link->Flink) {
        PLDR_DATA_TABLE_ENTRY entry = CONTAINING_RECORD(link, LDR_DATA_TABLE_ENTRY, InMemoryOrderLinks);
        if (hash == HashModuleName(&entry->BaseDllName)) return (HMODULE)entry->DllBase;
    }

    return NULL;
}

HMODULE xGetModuleHandle(LPCSTR lpModuleName) { return lpModuleName == NULL ? NULL : xGetModuleHandleByHash(djb2A(lpModuleName)); }

HMODULE xGetModuleHandleW(LPCWSTR szModuleName) { return szModuleName == NULL ? NULL : xGetModuleHandleByHash(djb2W(szModuleName)); }

static FARPROC FollowForwardedExport(const char *forwardStr) {
    WCHAR **parts = ParseForwardString(forwardStr);
    if (parts == NULL) return NULL;

    HMODULE module = xGetModuleHandleW(parts[0]);
    if (module == NULL) module = _LoadLibraryW(parts[0]);

    FARPROC result = NULL;
    if (module != NULL && parts[1][0] == L'#') {
        DWORD ordinal = 0;
        BOOL valid = parts[1][1] != L'\0';
        for (int i = 1; valid && parts[1][i] != L'\0'; i++) {
            WCHAR ch = parts[1][i];
            if (ch < L'0' || ch > L'9' || ordinal > (0xffffu - (ch - L'0')) / 10u) {
                valid = FALSE;
            } else {
                ordinal = ordinal * 10u + (ch - L'0');
            }
        }
        if (valid) result = xGetProcAddressByOrdinal(module, (WORD)ordinal);
    } else if (module != NULL) {
        char *functionName = WcharToChar(parts[1]);
        if (functionName != NULL) {
            result = xGetProcAddressByHash(module, djb2A(functionName));
            HeapFree(GetProcessHeap(), 0, functionName);
        }
    }

    HeapFree(GetProcessHeap(), 0, parts[0]);
    HeapFree(GetProcessHeap(), 0, parts[1]);
    HeapFree(GetProcessHeap(), 0, parts);
    return result;
}

static FARPROC ResolveExportRva(const EXPORT_VIEW *view, DWORD rva) {
    if (rva == 0 || !RvaRangeValid(rva, 1, view->imageSize)) return NULL;
    if (!IsForwardedExport(view, rva)) return (FARPROC)(view->base + rva);
    if (!RvaStringValid(view, rva)) return NULL;
    return FollowForwardedExport((const char *)(view->base + rva));
}

FARPROC xGetProcAddressByHash(HMODULE hModule, unsigned long long hash) {
    EXPORT_VIEW view;
    if (!GetExportView(hModule, &view)) return NULL;

    for (DWORD i = 0; i < view.directory->NumberOfNames; i++) {
        unsigned long long nameHash;
        if (!HashExportName(&view, view.names[i], &nameHash)) continue;
        if (nameHash != hash) continue;

        WORD index = view.nameOrdinals[i];
        if (index >= view.directory->NumberOfFunctions) return NULL;
        return ResolveExportRva(&view, view.functions[index]);
    }
    return NULL;
}

FARPROC xGetProcAddress(HMODULE hModule, LPCSTR lpProcName) { return lpProcName == NULL ? NULL : xGetProcAddressByHash(hModule, djb2A(lpProcName)); }

FARPROC xGetProcAddressByOrdinal(HMODULE hModule, WORD ordinal) {
    EXPORT_VIEW view;
    if (!GetExportView(hModule, &view)) return NULL;
    if (ordinal < view.directory->Base) return NULL;

    DWORD index = ordinal - view.directory->Base;
    if (index >= view.directory->NumberOfFunctions) return NULL;
    return ResolveExportRva(&view, view.functions[index]);
}

/*
 * LibraryLoaded
 *
 * Use: Check if a DLL is loaded into memory
 * Parameters: WCHAR string DLL Name
 * Return: BOOL for whether DLL is loaded in Process Memory
 */
BOOL LibraryLoaded(const WCHAR *dllName) { return GetLdrDataTableEntry(dllName) != NULL; }

static BOOL UnicodeStringMatches(const UNICODE_STRING *str, const WCHAR *value) {
    if (str == NULL || str->Buffer == NULL || value == NULL) return FALSE;

    int valueLength = StringLengthW(value);
    if ((SIZE_T)str->Length != (SIZE_T)valueLength * sizeof(WCHAR)) return FALSE;
    for (int i = 0; i < valueLength; i++) {
        if (ToLowerW(str->Buffer[i]) != ToLowerW(value[i])) return FALSE;
    }
    return TRUE;
}

PLDR_DATA_TABLE_ENTRY GetLdrDataTableEntry(const WCHAR *dllName) {
    if (dllName == NULL) return NULL;

    PPEB peb = GetPEB();
    if (peb == NULL || peb->Ldr == NULL) return NULL;

    PLIST_ENTRY head = &peb->Ldr->InMemoryOrderModuleList;
    for (PLIST_ENTRY link = head->Flink; link != head; link = link->Flink) {
        PLDR_DATA_TABLE_ENTRY entry = CONTAINING_RECORD(link, LDR_DATA_TABLE_ENTRY, InMemoryOrderLinks);
        if (UnicodeStringMatches(&entry->BaseDllName, dllName)) return entry;
    }
    return NULL;
}

WCHAR **ParseForwardString(const char *str) {
    if (str == NULL) return NULL;

    int length = StringLengthA(str);
    int separator = -1;
    for (int i = 0; i < length; i++) {
        if (str[i] == '.') {
            separator = i;
            break;
        }
    }
    if (separator <= 0 || separator >= length - 1) return NULL;

    WCHAR **parts = (WCHAR **)HeapAlloc(GetProcessHeap(), HEAP_ZERO_MEMORY, sizeof(WCHAR *) * 2);
    if (parts == NULL) return NULL;

    int functionLength = length - separator - 1;
    parts[0] = (WCHAR *)HeapAlloc(GetProcessHeap(), HEAP_ZERO_MEMORY, sizeof(WCHAR) * ((SIZE_T)separator + 5));
    parts[1] = (WCHAR *)HeapAlloc(GetProcessHeap(), HEAP_ZERO_MEMORY, sizeof(WCHAR) * ((SIZE_T)functionLength + 1));
    if (parts[0] == NULL || parts[1] == NULL) {
        if (parts[0] != NULL) HeapFree(GetProcessHeap(), 0, parts[0]);
        if (parts[1] != NULL) HeapFree(GetProcessHeap(), 0, parts[1]);
        HeapFree(GetProcessHeap(), 0, parts);
        return NULL;
    }

    for (int i = 0; i < separator; i++) parts[0][i] = (WCHAR)(unsigned char)str[i];
    parts[0][separator] = L'.';
    parts[0][separator + 1] = L'd';
    parts[0][separator + 2] = L'l';
    parts[0][separator + 3] = L'l';
    parts[0][separator + 4] = L'\0';

    for (int i = 0; i < functionLength; i++) parts[1][i] = (WCHAR)(unsigned char)str[separator + i + 1];
    parts[1][functionLength] = L'\0';
    return parts;
}

BOOL StringMatches(const WCHAR *str1, const WCHAR *str2) {
    if (str1 == NULL || str2 == NULL || StringLengthW(str1) != StringLengthW(str2)) {
        return FALSE;
    }

    for (int i = 0; str1[i] != '\0' && str2[i] != '\0'; i++) {
        if (ToLowerW(str1[i]) != ToLowerW(str2[i])) {
            return FALSE;
        }
    }
    return TRUE;
}

BOOL StringContains(const WCHAR *haystack, const WCHAR *needle) {
    if (haystack == NULL || needle == NULL) return FALSE;

    int haystackLength = StringLengthW(haystack);
    int needleLength = StringLengthW(needle);
    if (needleLength == 0) return TRUE;
    if (needleLength > haystackLength) return FALSE;

    for (int i = 0; i <= haystackLength - needleLength; i++) {
        BOOL found = TRUE;
        for (int j = 0; j < needleLength; j++) {
            if (ToLowerW(haystack[i + j]) != ToLowerW(needle[j])) {
                found = FALSE;
                break;
            }
        }
        if (found) return TRUE;
    }
    return FALSE;
}

int StringLengthW(const WCHAR *str) {
    int length;

    for (length = 0; str[length] != '\0'; length++) {
    }
    return length;
}

int StringLengthA(const char *str) {
    int length;

    for (length = 0; str[length] != '\0'; length++) {
    }
    return length;
}

WCHAR *CharToWchar(const char *str) {
    if (str == NULL) {
        return NULL;
    }

    int length = StringLengthA(str);

    WCHAR *wstr_t = (WCHAR *)HeapAlloc(GetProcessHeap(), HEAP_ZERO_MEMORY, sizeof(WCHAR) * ((SIZE_T)length + 1));
    if (wstr_t == NULL) return NULL;

    for (int i = 0; i < length; i++) {
        wstr_t[i] = str[i];
    }

    wstr_t[length] = '\0';
    return wstr_t;
}

char *WcharToChar(const WCHAR *wstr) {
    if (wstr == NULL) {
        return NULL;
    }

    int length = StringLengthW(wstr);

    char *str_t = (char *)HeapAlloc(GetProcessHeap(), HEAP_ZERO_MEMORY, sizeof(char) * ((SIZE_T)length + 1));
    if (str_t == NULL) return NULL;

    for (int i = 0; i < length; i++) {
        str_t[i] = (char)wstr[i];
    }

    str_t[length] = '\0';
    return str_t;
}

WCHAR ToLowerW(WCHAR ch) {
    if (ch > 0x40 && ch < 0x5B) {
        return ch + 0x20;
    }
    return ch;
}

char ToLowerA(char ch) {
    if (ch >= 'A' && ch <= 'Z') ch += 32;
    return ch;
}

PTEB GetTEB(void) {
#ifdef _WIN64
    return (PTEB)__readgsqword(0x30);
#else
    return (PTEB)(ULONG_PTR)__readfsdword(0x18);
#endif
}

PPEB GetPEB(void) {
#ifdef _WIN64
    return (PPEB)__readgsqword(0x60);
#else
    return (PPEB)(ULONG_PTR)__readfsdword(0x30);
#endif
}

DWORD xGetCurrentThreadId(void) { return (DWORD)(ULONG_PTR)GetTEB()->ClientId.UniqueThread; }

HANDLE xGetCurrentThread(void) { return ((HANDLE) ~(ULONG_PTR)1); }

DWORD xGetCurrentProcessId(void) { return (DWORD)(ULONG_PTR)GetTEB()->ClientId.UniqueProcess; }

HANDLE xGetCurrentProcess(void) { return ((HANDLE)(LONG_PTR)-1); }
