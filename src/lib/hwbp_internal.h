#pragma once

#include "lib/hwbp.h"

#if defined(__x86_64__) || defined(_M_X64)
#define RIP(exception) ((exception)->ContextRecord->Rip)
#define ARG1(exception) ((exception)->ContextRecord->Rcx)
#define ARG2(exception) ((exception)->ContextRecord->Rdx)
#define ARG3(exception) ((exception)->ContextRecord->R8)
#define ARG4(exception) ((exception)->ContextRecord->R9)
#define ARG5(exception) *(PVOID *)((exception)->ContextRecord->Rsp + sizeof(PVOID) * 5)
#define ARG6(exception) *(PVOID *)((exception)->ContextRecord->Rsp + sizeof(PVOID) * 6)
#define ARG7(exception) *(PVOID *)((exception)->ContextRecord->Rsp + sizeof(PVOID) * 7)
#else
#error "The hardware-breakpoint engine currently supports x86-64 only"
#endif

#define CONTINUE_EXECUTION(context) ((context)->EFlags |= (1u << 16))
#define EXCEPTION_CODE(exception) ((exception)->ExceptionRecord->ExceptionCode)

#define HB_PROPAGATION_POSITION 3
#define HB_USER_POSITION_COUNT 3
#define HB_DEBUG_REGISTER_COUNT 4

#define HB_DEBUG_ENABLE_MASK(position) (3ull << (2 * (position)))
#define HB_DEBUG_CONTROL_MASK(position) (15ull << (16 + 4 * (position)))

// PendingTls normally contains an HB_PENDING_THREAD pointer. This sentinel is
// used while the engine creates an internal context-update helper thread.
#define HB_PROPAGATION_TLS_SUPPRESSED ((PVOID)(ULONG_PTR)1)

#ifndef THREAD_CREATE_FLAGS_CREATE_SUSPENDED
#define THREAD_CREATE_FLAGS_CREATE_SUSPENDED 0x00000001
#endif

typedef struct _HB_HOOK_ENTRY {
    PVOID Address;
    PVOID VehHandle;
    ULONG Generation;
} HB_HOOK_ENTRY, *PHB_HOOK_ENTRY;

typedef struct _HB_ENGINE_STATE {
    SRWLOCK Lock;
    HB_HOOK_ENTRY Hooks[HB_USER_POSITION_COUNT];
    PVOID PropagationAddress;
    PVOID PropagationVeh;
    DWORD PendingTls;
    volatile LONG PendingCalls;
    ULONG NextGeneration;
} HB_ENGINE_STATE, *PHB_ENGINE_STATE;

PHB_ENGINE_STATE HBGetEngine(void);
Result HBApplyBreakpointToContext(PCONTEXT context, PVOID address, UINT position, BOOL enable);
Result HBSetThreadBreakpoint(DWORD thread_id, PVOID address, UINT position, BOOL enable);
Result HBSetProcessBreakpoint(PVOID address, UINT position, BOOL enable);

// The caller must hold engine->Lock while applying registered hooks.
Result HBApplyEngineToThreadLocked(PHB_ENGINE_STATE engine, HANDLE thread);
LONG CALLBACK HBPropagationHandler(PEXCEPTION_POINTERS exception);
