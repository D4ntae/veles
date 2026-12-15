#pragma once

#include <windows.h>
#include "lib/structs.h"
#include "config.h"

#define EXPAND_ARGS(...) __VA_ARGS__
#define STRINGIFY_INNER(value) #value
#define STRINGIFY(value) STRINGIFY_INNER(value)

/* Normal WinAPI and ntdll export routing. */
#ifdef API_HASHING_ALL
#define CALL_EXPORT(TYPE, NAME, MODULE_HASH, FUNCTION_HASH, ARGS)                                       \
    do {                                                                                                \
        TYPE p##NAME = (TYPE)xGetProcAddressByHash(xGetModuleHandleByHash(MODULE_HASH), FUNCTION_HASH); \
        return p##NAME ARGS;                                                                            \
    } while (0)
#else
#define CALL_EXPORT(TYPE, NAME, MODULE_HASH, FUNCTION_HASH, ARGS) \
    do {                                                          \
        return NAME ARGS;                                         \
    } while (0)
#endif

/* Kept separate so either category can gain its own routing options later. */
#define CALL_WINAPI(...) CALL_EXPORT(__VA_ARGS__)
#define CALL_NTDLL(...) CALL_EXPORT(__VA_ARGS__)

/* Syscall routing. */
#if SYSCALLS == CALL_DIRECT
#ifdef API_HASHING_ALL
#define CALL_SYSCALL(TYPE, NAME, HASH, ARGS) return DIRECT_HASH(HASH, EXPAND_ARGS ARGS)
#else
#define CALL_SYSCALL(TYPE, NAME, HASH, ARGS) return DIRECT(STRINGIFY(NAME), EXPAND_ARGS ARGS)
#endif
#elif SYSCALLS == CALL_INDIRECT
#ifdef API_HASHING_ALL
#define CALL_SYSCALL(TYPE, NAME, HASH, ARGS) return INDIRECT_HASH(HASH, EXPAND_ARGS ARGS)
#else
#define CALL_SYSCALL(TYPE, NAME, HASH, ARGS) return INDIRECT(STRINGIFY(NAME), EXPAND_ARGS ARGS)
#endif
#else
#define CALL_SYSCALL(TYPE, NAME, HASH, ARGS) CALL_NTDLL(TYPE, NAME, NTDLL_HASH, HASH, ARGS)
#endif

#define DEFINE_WINAPI_HOOK(RET, NAME, TYPE, MODULE, HASH, PARAMS, ARGS) \
    RET func_##NAME PARAMS { CALL_WINAPI(TYPE, NAME, MODULE, HASH, ARGS); }

#define DEFINE_NTDLL_HOOK(RET, NAME, TYPE, HASH, PARAMS, ARGS) \
    extern RET NTAPI NAME PARAMS;                              \
    RET func_##NAME PARAMS { CALL_NTDLL(TYPE, NAME, NTDLL_HASH, HASH, ARGS); }

#define DEFINE_SYSCALL_HOOK(RET, NAME, TYPE, HASH, PARAMS, ARGS) \
    extern RET NTAPI NAME PARAMS;                                \
    RET func_##NAME PARAMS { CALL_SYSCALL(TYPE, NAME, HASH, ARGS); }

/* add_hook:winapi begin */
LPVOID func_VirtualAlloc(IN LPVOID lpAddress, IN SIZE_T dwSize, IN DWORD flAllocationType, IN DWORD flProtect);
#define VirtualAlloc func_VirtualAlloc

BOOL func_GetThreadContext(HANDLE hThread, LPCONTEXT lpContext);
#define GetThreadContext func_GetThreadContext

BOOL func_SetThreadContext(HANDLE hThread, const CONTEXT *pContext);
#define SetThreadContext func_SetThreadContext

BOOL func_HeapFree(HANDLE hHeap, DWORD dwFlags, LPVOID lpMem);
#define HeapFree func_HeapFree

HANDLE func_GetProcessHeap(VOID);
#define GetProcessHeap func_GetProcessHeap
DWORD func_GetTempPathW(DWORD nBufferLength, LPWSTR lpBuffer);
#define GetTempPathW func_GetTempPathW
HANDLE func_CreateFileW(LPCWSTR lpFileName, DWORD dwDesiredAccess, DWORD dwShareMode, LPSECURITY_ATTRIBUTES lpSecurityAttributes, DWORD dwCreationDisposition, DWORD dwFlagsAndAttributes, HANDLE hTemplateFile);
#define CreateFileW func_CreateFileW
BOOL func_WriteFile(HANDLE hFile, LPCVOID lpBuffer, DWORD nNumberOfBytesToWrite, LPDWORD lpNumberOfBytesWritten, LPOVERLAPPED lpOverlapped);
#define WriteFile func_WriteFile
BOOL func_CloseHandle(HANDLE hObject);
#define CloseHandle func_CloseHandle
BOOL func_ReadFile(HANDLE hFile, LPVOID lpBuffer, DWORD nNumberOfBytesToRead, LPDWORD lpNumberOfBytesRead, LPOVERLAPPED lpOverlapped);
#define ReadFile func_ReadFile
DECLSPEC_ALLOCATOR LPVOID func_HeapAlloc(HANDLE hHeap, DWORD dwFlags, SIZE_T dwBytes);
#define HeapAlloc func_HeapAlloc
HMODULE func_LoadLibraryA(LPCSTR lpLibFileName);
#define LoadLibraryA func_LoadLibraryA
BOOL func_GetModuleHandleExA(DWORD dwFlags, LPCSTR lpModuleName, HMODULE *phModule);
#define GetModuleHandleExA func_GetModuleHandleExA
HANDLE func_CreateFileA(LPCSTR lpFileName, DWORD dwDesiredAccess, DWORD dwShareMode, LPSECURITY_ATTRIBUTES lpSecurityAttributes, DWORD dwCreationDisposition, DWORD dwFlagsAndAttributes, HANDLE hTemplateFile);
#define CreateFileA func_CreateFileA
/* add_hook:winapi end */

/* add_hook:ntdll begin */
ULONG func_EtwEventWriteFull(REGHANDLE RegHandle, PCEVENT_DESCRIPTOR EventDescriptor, USHORT EventProperty, LPCGUID ActivityId, LPCGUID RelatedActivityId, ULONG UserDataCount, PEVENT_DATA_DESCRIPTOR UserData);
#define EtwEventWriteFull func_EtwEventWriteFull
NTSTATUS func_TpAllocWait(PTP_WAIT *WaitReturn, PTP_WAIT_CALLBACK Callback, PVOID Context, PTP_CALLBACK_ENVIRON CallbackEnviron);
#define TpAllocWait func_TpAllocWait
VOID func_TpSetWait(PTP_WAIT Wait, HANDLE Handle, PLARGE_INTEGER Timeout);
#define TpSetWait func_TpSetWait
/* add_hook:ntdll end */

/* add_hook:syscall begin */
NTSTATUS func_NtGetContextThread(HANDLE ThreadHandle, PCONTEXT ThreadContext);
#define NtGetContextThread func_NtGetContextThread

NTSTATUS func_NtSetContextThread(HANDLE ThreadHandle, PCONTEXT ThreadContext);
#define NtSetContextThread func_NtSetContextThread

NTSTATUS func_NtQueryVirtualMemory(HANDLE ProcessHandle, PVOID BaseAddress, MEMORY_INFORMATION_CLASS MemoryInformationClass, PVOID MemoryInformation, SIZE_T MemoryInformationLength, PSIZE_T ReturnLength);
#define NtQueryVirtualMemory func_NtQueryVirtualMemory

NTSTATUS func_NtProtectVirtualMemory(HANDLE ProcessHandle, PVOID *BaseAddress, PSIZE_T RegionSize, ULONG NewProtection, PULONG OldProtection);
#define NtProtectVirtualMemory func_NtProtectVirtualMemory

NTSTATUS func_NtQuerySystemInformation(SYSTEM_INFORMATION_CLASS SystemInformationClass, PVOID SystemInformation, ULONG SystemInformationLength, PULONG ReturnLength);
#define NtQuerySystemInformation func_NtQuerySystemInformation

NTSTATUS func_NtAllocateVirtualMemory(HANDLE ProcessHandle, PVOID *BaseAddress, ULONG_PTR ZeroBits, PSIZE_T RegionSize, ULONG AllocationType, ULONG PageProtection);
#define NtAllocateVirtualMemory func_NtAllocateVirtualMemory

NTSTATUS func_NtFreeVirtualMemory(HANDLE ProcessHandle, PVOID *BaseAddress, PSIZE_T RegionSize, ULONG FreeType);
#define NtFreeVirtualMemory func_NtFreeVirtualMemory
NTSTATUS func_NtWaitForSingleObject(HANDLE Handle, BOOLEAN Alertable, PLARGE_INTEGER Timeout);
#define NtWaitForSingleObject func_NtWaitForSingleObject
NTSTATUS func_NtCreateSection(PHANDLE SectionHandle, ACCESS_MASK DesiredAccess, PCOBJECT_ATTRIBUTES ObjectAttributes, PLARGE_INTEGER MaximumSize, ULONG SectionPageProtection, ULONG AllocationAttributes, HANDLE FileHandle);
#define NtCreateSection func_NtCreateSection
NTSTATUS func_NtMapViewOfSection(HANDLE SectionHandle, HANDLE ProcessHandle, PVOID *BaseAddress, ULONG_PTR ZeroBits, SIZE_T CommitSize, PLARGE_INTEGER SectionOffset, PSIZE_T ViewSize, SECTION_INHERIT InheritDisposition, ULONG AllocationType, ULONG PageProtection);
#define NtMapViewOfSection func_NtMapViewOfSection
NTSTATUS func_NtClose(HANDLE Handle);
#define NtClose func_NtClose
NTSTATUS func_NtTerminateThread(HANDLE ThreadHandle, NTSTATUS ExitStatus);
#define NtTerminateThread func_NtTerminateThread
/* add_hook:syscall end */
