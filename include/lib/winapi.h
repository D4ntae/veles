#pragma once

#include "structs.h"

typedef struct _EXPORT_VIEW {
    ULONG_PTR base;
    DWORD imageSize;
    DWORD exportRva;
    DWORD exportSize;
    PIMAGE_EXPORT_DIRECTORY directory;
    DWORD *names;
    WORD *nameOrdinals;
    DWORD *functions;
} EXPORT_VIEW;

PTEB GetTEB(void);
PPEB GetPEB(void);

HMODULE xGetModuleHandle(LPCSTR lpModuleName);
HMODULE xGetModuleHandleW(LPCWSTR szModuleName);
HMODULE xGetModuleHandleByHash(unsigned long long hash);

FARPROC xGetProcAddress(HMODULE hModule, LPCSTR lpProcName);
FARPROC xGetProcAddressByHash(HMODULE hModule, unsigned long long hash);
FARPROC xGetProcAddressByOrdinal(HMODULE hModule, WORD ordinal);

DWORD xGetCurrentThreadId(void);
HANDLE xGetCurrentThread(void);
DWORD xGetCurrentProcessId(void);
HANDLE xGetCurrentProcess(void);

PLDR_DATA_TABLE_ENTRY GetLdrDataTableEntry(const WCHAR *dllName);
BOOL LibraryLoaded(const WCHAR *dllName);
HMODULE _LoadLibraryW(const WCHAR *dllName);
BOOL StringContains(const WCHAR *haystack, const WCHAR *needle);
BOOL StringMatches(const WCHAR *str1, const WCHAR *str2);
int StringLengthW(const WCHAR *str);
int StringLengthA(const char *str);
PWCHAR CharToWchar(const char *str);
char *WcharToChar(const WCHAR *wstr);
PWCHAR *ParseForwardString(const char *str);
WCHAR ToLowerW(WCHAR ch);
char ToLowerA(char ch);
