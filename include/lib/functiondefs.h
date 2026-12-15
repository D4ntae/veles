#pragma once

#include <windows.h>
#include "lib/structs.h"

/* add_hook:winapi begin */
typedef LPVOID(WINAPI *VIRTUALALLOC)(IN LPVOID lpAddress, IN SIZE_T dwSize, IN DWORD flAllocationType, IN DWORD flProtect);
typedef BOOL(WINAPI *GETTHREADCONTEXT)(IN HANDLE hThread, IN OUT LPCONTEXT lpContext);
typedef BOOL(WINAPI *SETTHREADCONTEXT)(IN HANDLE hThread, IN OUT const CONTEXT *lpContext);
typedef VOID(WINAPI *GETSYSTEMINFO)(OUT LPSYSTEM_INFO lpSystemInfo);
typedef int(WINAPI *GETSYSTEMMETRICS)(IN int nIndex);
typedef BOOL(WINAPI *CREATEPROCESSW)(IN LPCWSTR lpApplicationName, IN OUT LPWSTR lpCommandLine, IN LPSECURITY_ATTRIBUTES lpProcessAttributes, IN LPSECURITY_ATTRIBUTES lpThreadAttributes, IN BOOL bInheritHandles, IN DWORD dwCreationFlags, IN LPVOID lpEnvironment, IN LPCWSTR lpCurrentDirectory, IN LPSTARTUPINFOW lpStartupInfo, OUT LPPROCESS_INFORMATION lpProcessInformation);
typedef HANDLE(WINAPI *OPENPROCESS)(IN DWORD dwDesiredAccess, IN BOOL bInheritHandle, IN DWORD dwProcessId);
typedef BOOL(WINAPI *CLOSEHANDLE)(IN HANDLE hObject);
typedef BOOL(WINAPI *INITIALIZEPROCTHREADATTRIBUTELIST)(OUT LPPROC_THREAD_ATTRIBUTE_LIST lpAttributeList, IN DWORD dwAttributeCount, IN DWORD dwFlags, IN OUT PSIZE_T lpSize);
typedef BOOL(WINAPI *UPDATEPROCTHREADATTRIBUTE)(IN OUT LPPROC_THREAD_ATTRIBUTE_LIST lpAttributeList, IN DWORD dwFlags, IN DWORD_PTR Attribute, IN PVOID lpValue, IN SIZE_T cbSize, OUT PVOID lpPreviousValue, IN PSIZE_T lpReturnSize);
typedef VOID(WINAPI *DELETEPROCTHREADATTRIBUTELIST)(IN OUT LPPROC_THREAD_ATTRIBUTE_LIST lpAttributeList);
typedef BOOL(WINAPI *HEAPFREE)(IN HANDLE hHeap, IN DWORD dwFlags, IN LPVOID lpMem);
typedef HANDLE(WINAPI *GETPROCESSHEAP)(VOID);
typedef DWORD(WINAPI *GETTEMPPATHW)(IN DWORD nBufferLength, OUT LPWSTR lpBuffer);
typedef HANDLE(WINAPI *CREATEFILEW)(IN LPCWSTR lpFileName, IN DWORD dwDesiredAccess, IN DWORD dwShareMode, IN LPSECURITY_ATTRIBUTES lpSecurityAttributes OPTIONAL, IN DWORD dwCreationDisposition, IN DWORD dwFlagsAndAttributes, IN HANDLE hTemplateFile OPTIONAL);
typedef BOOL(WINAPI *WRITEFILE)(IN HANDLE hFile, IN LPCVOID lpBuffer, IN DWORD nNumberOfBytesToWrite, OUT LPDWORD lpNumberOfBytesWritten OPTIONAL, IN OUT LPOVERLAPPED lpOverlapped OPTIONAL);
typedef BOOL(WINAPI *READFILE)(IN HANDLE hFile, OUT LPVOID lpBuffer, IN DWORD nNumberOfBytesToRead, OUT LPDWORD lpNumberOfBytesRead OPTIONAL, IN OUT LPOVERLAPPED lpOverlapped OPTIONAL);
typedef LPVOID(WINAPI *HEAPALLOC)(IN HANDLE hHeap, IN DWORD dwFlags, IN SIZE_T dwBytes);
typedef HMODULE(WINAPI *LOADLIBRARYA)(IN LPCSTR lpLibFileName);
typedef BOOL(WINAPI *GETMODULEHANDLEEXA)(IN DWORD dwFlags, IN LPCSTR lpModuleName OPTIONAL, OUT HMODULE *phModule);
typedef HANDLE(WINAPI *CREATEFILEA)(IN LPCSTR lpFileName, IN DWORD dwDesiredAccess, IN DWORD dwShareMode, IN LPSECURITY_ATTRIBUTES lpSecurityAttributes OPTIONAL, IN DWORD dwCreationDisposition, IN DWORD dwFlagsAndAttributes, IN HANDLE hTemplateFile OPTIONAL);
/* add_hook:winapi end */

/* add_hook:ntdll begin */
typedef PVOID(NTAPI *RTLADDVECTOREDEXCEPTIONHANDLER)(IN ULONG First, IN PVECTORED_EXCEPTION_HANDLER Handler);
typedef NTSTATUS(NTAPI *RTLREMOVEVECTOREDEXCEPTIONHANDLER)(IN PVOID handle);
typedef ULONG(NTAPI *ETWEVENTWRITEFULL)(IN REGHANDLE RegHandle, IN PCEVENT_DESCRIPTOR EventDescriptor, IN USHORT EventProperty, IN LPCGUID ActivityId, IN LPCGUID RelatedActivityId, IN ULONG UserDataCount, IN PEVENT_DATA_DESCRIPTOR UserData);
typedef NTSTATUS(NTAPI *TPALLOCWAIT)(OUT PTP_WAIT *WaitReturn, IN PTP_WAIT_CALLBACK Callback, IN OUT PVOID Context, IN PTP_CALLBACK_ENVIRON CallbackEnviron);
typedef VOID(NTAPI *TPSETWAIT)(IN OUT PTP_WAIT Wait, IN HANDLE Handle, IN PLARGE_INTEGER Timeout);
/* add_hook:ntdll end */

/* add_hook:syscall begin */
typedef NTSTATUS(NTAPI *NTGETCONTEXTTHREAD)(IN HANDLE ThreadHandle, IN OUT PCONTEXT ThreadContext);
typedef NTSTATUS(NTAPI *NTSETCONTEXTTHREAD)(IN HANDLE ThreadHandle, IN PCONTEXT ThreadContext);
typedef NTSTATUS(NTAPI *NTCREATETHREADEX)(OUT PHANDLE ThreadHandle, IN ACCESS_MASK DesiredAccess, IN PVOID ObjectAttributes, IN HANDLE ProcessHandle, IN PVOID StartRoutine, IN PVOID Argument, IN ULONG CreateFlags, IN SIZE_T ZeroBits, IN SIZE_T StackSize, IN SIZE_T MaximumStackSize, IN PVOID AttributeList);
typedef NTSTATUS(NTAPI *NTQUERYVIRTUALMEMORY)(IN HANDLE ProcessHandle, IN PVOID BaseAddress, IN MEMORY_INFORMATION_CLASS MemoryInformationClass, OUT PVOID MemoryInformation, IN SIZE_T MemoryInformationLength, OUT PSIZE_T ReturnLength);
typedef NTSTATUS(NTAPI *NTPROTECTVIRTUALMEMORY)(IN HANDLE ProcessHandle, IN OUT PVOID *BaseAddress, IN OUT PSIZE_T RegionSize, IN ULONG NewProtection, OUT PULONG OldProtection);
typedef NTSTATUS(NTAPI *NTQUERYSYSTEMINFORMATION)(IN SYSTEM_INFORMATION_CLASS SystemInformationClass, OUT PVOID SystemInformation, IN ULONG SystemInformationLength, OUT PULONG ReturnLength);
typedef NTSTATUS(NTAPI *NTALLOCATEVIRTUALMEMORY)(IN HANDLE ProcessHandle, IN OUT PVOID *BaseAddress, IN ULONG_PTR ZeroBits, IN OUT PSIZE_T RegionSize, IN ULONG AllocationType, IN ULONG PageProtection);
typedef NTSTATUS(NTAPI *NTFREEVIRTUALMEMORY)(IN HANDLE ProcessHandle, IN OUT PVOID *BaseAddress, IN OUT PSIZE_T RegionSize, IN ULONG FreeType);
typedef NTSTATUS(NTAPI *NTWAITFORSINGLEOBJECT)(IN HANDLE Handle, IN BOOLEAN Alertable, IN PLARGE_INTEGER Timeout);
typedef NTSTATUS(NTAPI *NTCREATESECTION)(OUT PHANDLE SectionHandle, IN ACCESS_MASK DesiredAccess, IN PCOBJECT_ATTRIBUTES ObjectAttributes, IN PLARGE_INTEGER MaximumSize, IN ULONG SectionPageProtection, IN ULONG AllocationAttributes, IN HANDLE FileHandle);
typedef NTSTATUS(NTAPI *NTMAPVIEWOFSECTION)(IN HANDLE SectionHandle, IN HANDLE ProcessHandle, IN OUT PVOID *BaseAddress, IN ULONG_PTR ZeroBits, IN SIZE_T CommitSize, IN OUT PLARGE_INTEGER SectionOffset, IN OUT PSIZE_T ViewSize, IN SECTION_INHERIT InheritDisposition, IN ULONG AllocationType, IN ULONG PageProtection);
typedef NTSTATUS(NTAPI *NTCLOSE)(IN HANDLE Handle);
typedef NTSTATUS(NTAPI *NTTERMINATETHREAD)(IN HANDLE ThreadHandle, IN NTSTATUS ExitStatus);
/* add_hook:syscall end */
