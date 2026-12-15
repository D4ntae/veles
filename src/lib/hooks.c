#include "Windows.h"
#include "config.h"
#include "lib/functiondefs.h"
#include "lib/hashing.h"
#include "lib/syscalls.h"
#include "lib/hooks.h"

/* The public hook aliases are intended for callers. Undefine them while
 * defining the wrappers so normal routing reaches the imported functions
 * instead of recursively calling the wrappers themselves. */
#undef VirtualAlloc
#undef GetThreadContext
#undef SetThreadContext
#undef HeapFree
#undef GetProcessHeap
#undef GetTempPathW
#undef CreateFileW
#undef WriteFile
#undef CloseHandle
#undef ReadFile
#undef HeapAlloc
#undef LoadLibraryA
#undef GetModuleHandleExA
#undef CreateFileA
#undef EtwEventWriteFull
#undef TpAllocWait
#undef TpSetWait
#undef NtGetContextThread
#undef NtSetContextThread
#undef NtQueryVirtualMemory
#undef NtProtectVirtualMemory
#undef NtQuerySystemInformation
#undef NtAllocateVirtualMemory
#undef NtFreeVirtualMemory
#undef NtWaitForSingleObject
#undef NtCreateSection
#undef NtMapViewOfSection
#undef NtClose
#undef NtTerminateThread

// clang-format off
/* add_hook:winapi begin */
DEFINE_WINAPI_HOOK(
    LPVOID,
    VirtualAlloc,
    VIRTUALALLOC,
    KERNEL32_HASH,
    VIRTUALALLOC_HASH,
    (LPVOID lpAddress, SIZE_T dwSize, DWORD flAllocationType, DWORD flProtect),
    (lpAddress, dwSize, flAllocationType, flProtect))

DEFINE_WINAPI_HOOK(
    BOOL,
    GetThreadContext,
    GETTHREADCONTEXT,
    KERNEL32_HASH,
    GETTHREADCONTEXT_HASH,
    (HANDLE hThread, LPCONTEXT lpContext),
    (hThread, lpContext))

DEFINE_WINAPI_HOOK(
    BOOL,
    SetThreadContext,
    SETTHREADCONTEXT,
    KERNEL32_HASH,
    SETTHREADCONTEXT_HASH,
    (HANDLE hThread, const CONTEXT *pContext),
    (hThread, pContext))
DEFINE_WINAPI_HOOK(
    BOOL,
    HeapFree,
    HEAPFREE,
    KERNEL32_HASH,
    HEAPFREE_HASH,
    (HANDLE hHeap, DWORD dwFlags, LPVOID lpMem),
    (hHeap, dwFlags, lpMem))
DEFINE_WINAPI_HOOK(
    HANDLE,
    GetProcessHeap,
    GETPROCESSHEAP,
    KERNEL32_HASH,
    GETPROCESSHEAP_HASH,
    (VOID),
    ())
DEFINE_WINAPI_HOOK(
    DWORD,
    GetTempPathW,
    GETTEMPPATHW,
    KERNEL32_HASH,
    GETTEMPPATHW_HASH,
    (DWORD nBufferLength, LPWSTR lpBuffer),
    (nBufferLength, lpBuffer))
DEFINE_WINAPI_HOOK(
    HANDLE,
    CreateFileW,
    CREATEFILEW,
    KERNEL32_HASH,
    CREATEFILEW_HASH,
    (LPCWSTR lpFileName, DWORD dwDesiredAccess, DWORD dwShareMode, LPSECURITY_ATTRIBUTES lpSecurityAttributes, DWORD dwCreationDisposition, DWORD dwFlagsAndAttributes, HANDLE hTemplateFile),
    (lpFileName, dwDesiredAccess, dwShareMode, lpSecurityAttributes, dwCreationDisposition, dwFlagsAndAttributes, hTemplateFile))
DEFINE_WINAPI_HOOK(
    BOOL,
    WriteFile,
    WRITEFILE,
    KERNEL32_HASH,
    WRITEFILE_HASH,
    (HANDLE hFile, LPCVOID lpBuffer, DWORD nNumberOfBytesToWrite, LPDWORD lpNumberOfBytesWritten, LPOVERLAPPED lpOverlapped),
    (hFile, lpBuffer, nNumberOfBytesToWrite, lpNumberOfBytesWritten, lpOverlapped))
DEFINE_WINAPI_HOOK(
    BOOL,
    CloseHandle,
    CLOSEHANDLE,
    KERNEL32_HASH,
    CLOSEHANDLE_HASH,
    (HANDLE hObject),
    (hObject))
DEFINE_WINAPI_HOOK(
    BOOL,
    ReadFile,
    READFILE,
    KERNEL32_HASH,
    READFILE_HASH,
    (HANDLE hFile, LPVOID lpBuffer, DWORD nNumberOfBytesToRead, LPDWORD lpNumberOfBytesRead, LPOVERLAPPED lpOverlapped),
    (hFile, lpBuffer, nNumberOfBytesToRead, lpNumberOfBytesRead, lpOverlapped))
DEFINE_WINAPI_HOOK(
    DECLSPEC_ALLOCATOR LPVOID,
    HeapAlloc,
    HEAPALLOC,
    KERNEL32_HASH,
    HEAPALLOC_HASH,
    (HANDLE hHeap, DWORD dwFlags, SIZE_T dwBytes),
    (hHeap, dwFlags, dwBytes))
DEFINE_WINAPI_HOOK(
    HMODULE,
    LoadLibraryA,
    LOADLIBRARYA,
    KERNEL32_HASH,
    LOADLIBRARYA_HASH,
    (LPCSTR lpLibFileName),
    (lpLibFileName))
DEFINE_WINAPI_HOOK(
    BOOL,
    GetModuleHandleExA,
    GETMODULEHANDLEEXA,
    KERNEL32_HASH,
    GETMODULEHANDLEEXA_HASH,
    (DWORD dwFlags, LPCSTR lpModuleName, HMODULE * phModule),
    (dwFlags, lpModuleName, phModule))
DEFINE_WINAPI_HOOK(
    HANDLE,
    CreateFileA,
    CREATEFILEA,
    KERNEL32_HASH,
    CREATEFILEA_HASH,
    (LPCSTR lpFileName, DWORD dwDesiredAccess, DWORD dwShareMode, LPSECURITY_ATTRIBUTES lpSecurityAttributes, DWORD dwCreationDisposition, DWORD dwFlagsAndAttributes, HANDLE hTemplateFile),
    (lpFileName, dwDesiredAccess, dwShareMode, lpSecurityAttributes, dwCreationDisposition, dwFlagsAndAttributes, hTemplateFile))
/* add_hook:winapi end */

/* add_hook:ntdll begin */
DEFINE_NTDLL_HOOK(
    ULONG,
    EtwEventWriteFull,
    ETWEVENTWRITEFULL,
    ETWEVENTWRITEFULL_HASH,
    (REGHANDLE RegHandle, PCEVENT_DESCRIPTOR EventDescriptor, USHORT EventProperty, LPCGUID ActivityId, LPCGUID RelatedActivityId, ULONG UserDataCount, PEVENT_DATA_DESCRIPTOR UserData),
    (RegHandle, EventDescriptor, EventProperty, ActivityId, RelatedActivityId, UserDataCount, UserData))
DEFINE_NTDLL_HOOK(
    NTSTATUS,
    TpAllocWait,
    TPALLOCWAIT,
    TPALLOCWAIT_HASH,
    (PTP_WAIT * WaitReturn, PTP_WAIT_CALLBACK Callback, PVOID Context, PTP_CALLBACK_ENVIRON CallbackEnviron),
    (WaitReturn, Callback, Context, CallbackEnviron))
DEFINE_NTDLL_HOOK(
    VOID,
    TpSetWait,
    TPSETWAIT,
    TPSETWAIT_HASH,
    (PTP_WAIT Wait, HANDLE Handle, PLARGE_INTEGER Timeout),
    (Wait, Handle, Timeout))
/* add_hook:ntdll end */

/* add_hook:syscall begin */
DEFINE_SYSCALL_HOOK(
    NTSTATUS,
    NtGetContextThread,
    NTGETCONTEXTTHREAD,
    NTGETCONTEXTTHREAD_HASH,
    (HANDLE ThreadHandle, PCONTEXT ThreadContext),
    (ThreadHandle, ThreadContext))

DEFINE_SYSCALL_HOOK(
    NTSTATUS,
    NtSetContextThread,
    NTSETCONTEXTTHREAD,
    NTSETCONTEXTTHREAD_HASH,
    (HANDLE ThreadHandle, PCONTEXT ThreadContext),
    (ThreadHandle, ThreadContext))

DEFINE_SYSCALL_HOOK(
    NTSTATUS,
    NtQueryVirtualMemory,
    NTQUERYVIRTUALMEMORY,
    NTQUERYVIRTUALMEMORY_HASH,
    (HANDLE ProcessHandle, PVOID BaseAddress, MEMORY_INFORMATION_CLASS MemoryInformationClass, PVOID MemoryInformation, SIZE_T MemoryInformationLength, PSIZE_T ReturnLength),
    (ProcessHandle, BaseAddress, MemoryInformationClass, MemoryInformation, MemoryInformationLength, ReturnLength))

DEFINE_SYSCALL_HOOK(
    NTSTATUS,
    NtProtectVirtualMemory,
    NTPROTECTVIRTUALMEMORY,
    NTPROTECTVIRTUALMEMORY_HASH,
    (HANDLE ProcessHandle, PVOID *BaseAddress, PSIZE_T RegionSize, ULONG NewProtection, PULONG OldProtection),
    (ProcessHandle, BaseAddress, RegionSize, NewProtection, OldProtection))

DEFINE_SYSCALL_HOOK(
    NTSTATUS,
    NtQuerySystemInformation,
    NTQUERYSYSTEMINFORMATION,
    NTQUERYSYSTEMINFORMATION_HASH,
    (SYSTEM_INFORMATION_CLASS SystemInformationClass, PVOID SystemInformation, ULONG SystemInformationLength, PULONG ReturnLength),
    (SystemInformationClass, SystemInformation, SystemInformationLength, ReturnLength))

DEFINE_SYSCALL_HOOK(
    NTSTATUS,
    NtAllocateVirtualMemory,
    NTALLOCATEVIRTUALMEMORY,
    NTALLOCATEVIRTUALMEMORY_HASH,
    (HANDLE ProcessHandle, PVOID *BaseAddress, ULONG_PTR ZeroBits, PSIZE_T RegionSize, ULONG AllocationType, ULONG PageProtection),
    (ProcessHandle, BaseAddress, ZeroBits, RegionSize, AllocationType, PageProtection))

DEFINE_SYSCALL_HOOK(
    NTSTATUS,
    NtFreeVirtualMemory,
    NTFREEVIRTUALMEMORY,
    NTFREEVIRTUALMEMORY_HASH,
    (HANDLE ProcessHandle, PVOID *BaseAddress, PSIZE_T RegionSize, ULONG FreeType),
    (ProcessHandle, BaseAddress, RegionSize, FreeType))
DEFINE_SYSCALL_HOOK(
    NTSTATUS,
    NtWaitForSingleObject,
    NTWAITFORSINGLEOBJECT,
    NTWAITFORSINGLEOBJECT_HASH,
    (HANDLE Handle, BOOLEAN Alertable, PLARGE_INTEGER Timeout),
    (Handle, Alertable, Timeout))
DEFINE_SYSCALL_HOOK(
    NTSTATUS,
    NtCreateSection,
    NTCREATESECTION,
    NTCREATESECTION_HASH,
    (PHANDLE SectionHandle, ACCESS_MASK DesiredAccess, PCOBJECT_ATTRIBUTES ObjectAttributes, PLARGE_INTEGER MaximumSize, ULONG SectionPageProtection, ULONG AllocationAttributes, HANDLE FileHandle),
    (SectionHandle, DesiredAccess, ObjectAttributes, MaximumSize, SectionPageProtection, AllocationAttributes, FileHandle))
DEFINE_SYSCALL_HOOK(
    NTSTATUS,
    NtMapViewOfSection,
    NTMAPVIEWOFSECTION,
    NTMAPVIEWOFSECTION_HASH,
    (HANDLE SectionHandle, HANDLE ProcessHandle, PVOID * BaseAddress, ULONG_PTR ZeroBits, SIZE_T CommitSize, PLARGE_INTEGER SectionOffset, PSIZE_T ViewSize, SECTION_INHERIT InheritDisposition, ULONG AllocationType, ULONG PageProtection),
    (SectionHandle, ProcessHandle, BaseAddress, ZeroBits, CommitSize, SectionOffset, ViewSize, InheritDisposition, AllocationType, PageProtection))
DEFINE_SYSCALL_HOOK(
    NTSTATUS,
    NtClose,
    NTCLOSE,
    NTCLOSE_HASH,
    (HANDLE Handle),
    (Handle))
DEFINE_SYSCALL_HOOK(
    NTSTATUS,
    NtTerminateThread,
    NTTERMINATETHREAD,
    NTTERMINATETHREAD_HASH,
    (HANDLE ThreadHandle, NTSTATUS ExitStatus),
    (ThreadHandle, ExitStatus))
/* add_hook:syscall end */
// clang-format on
