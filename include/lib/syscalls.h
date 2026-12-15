#pragma once
#include <windows.h>
#include "winapi.h"
#include "hashing.h"

BOOL GetSyscallId(PVOID pModuleBase, DWORD *SyscallId, const char *fnctolookfor);
BOOL GetSyscallIdByHash(PVOID pModuleBase, DWORD *SyscallId, unsigned long long fnctolookforhash);
extern VOID setup(DWORD id, LPVOID jmptofake);
extern NTSTATUS executioner();
extern NTSTATUS executioner_direct();

#define DIRECT(name, ...)                                   \
    ({                                                      \
        HANDLE hNtdll = xGetModuleHandleByHash(NTDLL_HASH); \
        DWORD SyscallId = 0;                                \
        GetSyscallId(hNtdll, &SyscallId, name);             \
        setup(SyscallId, NULL);                             \
        executioner_direct(__VA_ARGS__);                    \
    })

#define DIRECT_HASH(hash, ...)                              \
    ({                                                      \
        HANDLE hNtdll = xGetModuleHandleByHash(NTDLL_HASH); \
        DWORD SyscallId = 0;                                \
        GetSyscallIdByHash(hNtdll, &SyscallId, hash);       \
        setup(SyscallId, NULL);                             \
        executioner_direct(__VA_ARGS__);                    \
    })

#define INDIRECT(name, ...)                                                                   \
    ({                                                                                        \
        HANDLE hNtdll = xGetModuleHandleByHash(NTDLL_HASH);                                   \
        DWORD SyscallId = 0;                                                                  \
        LPVOID spoofJump = ((char *)xGetProcAddressByHash(hNtdll, NTADDBOOTENTRY_HASH)) + 18; \
        GetSyscallId(hNtdll, &SyscallId, name);                                               \
        setup(SyscallId, spoofJump);                                                          \
        executioner(__VA_ARGS__);                                                             \
    })

#define INDIRECT_HASH(hash, ...)                                                              \
    ({                                                                                        \
        HANDLE hNtdll = xGetModuleHandleByHash(NTDLL_HASH);                                   \
        DWORD SyscallId = 0;                                                                  \
        LPVOID spoofJump = ((char *)xGetProcAddressByHash(hNtdll, NTADDBOOTENTRY_HASH)) + 18; \
        GetSyscallIdByHash(hNtdll, &SyscallId, hash);                                         \
        setup(SyscallId, spoofJump);                                                          \
        executioner(__VA_ARGS__);                                                             \
    })
