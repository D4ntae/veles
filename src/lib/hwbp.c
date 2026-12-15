#include "Windows.h"
#include "lib/cstdlib.h"
#include "lib/hashing.h"
#include "hwbp_internal.h"
#include "lib/log.h"
#include "lib/winapi.h"

static HB_ENGINE_STATE Engine;

PHB_ENGINE_STATE HBGetEngine(void) { return &Engine; }

Result hwbp_apply_current_thread(void) {
#if !defined(__x86_64__) && !defined(_M_X64)
    return RESULT_APP("hardware breakpoints are not supported on this architecture");
#else
    PHB_ENGINE_STATE engine = HBGetEngine();
    AcquireSRWLockShared(&engine->Lock);

    DWORD thread_id = xGetCurrentThreadId();
    Result result = RESULT_OK;

    if (engine->PropagationVeh != NULL) {
        result = HBSetThreadBreakpoint(thread_id, engine->PropagationAddress, HB_PROPAGATION_POSITION, TRUE);
    }

    for (UINT position = 0; !RESULT_FAILED(result) && position < HB_USER_POSITION_COUNT; position++) {
        if (engine->Hooks[position].Address != NULL) {
            result = HBSetThreadBreakpoint(thread_id, engine->Hooks[position].Address, position, TRUE);
        }
    }

    ReleaseSRWLockShared(&engine->Lock);
    return result;
#endif
}

Result hwbp_enable_thread_propagation(void) {
#if !defined(__x86_64__) && !defined(_M_X64)
    return RESULT_APP("hardware-breakpoint propagation is not supported on this architecture");
#else
    PHB_ENGINE_STATE engine = HBGetEngine();
    AcquireSRWLockExclusive(&engine->Lock);

    Result result = RESULT_OK;
    if (engine->PropagationVeh != NULL) {
        goto cleanup;
    }

    PVOID address = xGetProcAddressByHash(xGetModuleHandleByHash(NTDLL_HASH), NTCREATETHREADEX_HASH);
    if (address == NULL) {
        result = RESULT_APP("failed to resolve NtCreateThreadEx");
        goto cleanup;
    }

    DWORD tls_index = TlsAlloc();
    if (tls_index == TLS_OUT_OF_INDEXES) {
        result = RESULT_WINAPI("TlsAlloc");
        goto cleanup;
    }

    engine->PropagationAddress = address;
    engine->PendingTls = tls_index;
    engine->PropagationVeh = AddVectoredExceptionHandler(1, HBPropagationHandler);
    if (engine->PropagationVeh == NULL) {
        result = RESULT_WINAPI("AddVectoredExceptionHandler");
        TlsFree(tls_index);
        engine->PropagationAddress = NULL;
        engine->PendingTls = TLS_OUT_OF_INDEXES;
        goto cleanup;
    }

    result = HBSetProcessBreakpoint(address, HB_PROPAGATION_POSITION, TRUE);
    if (RESULT_FAILED(result)) {
        HBSetProcessBreakpoint(address, HB_PROPAGATION_POSITION, FALSE);
        RemoveVectoredExceptionHandler(engine->PropagationVeh);
        TlsFree(tls_index);
        engine->PropagationAddress = NULL;
        engine->PropagationVeh = NULL;
        engine->PendingTls = TLS_OUT_OF_INDEXES;
    }

cleanup:
    ReleaseSRWLockExclusive(&engine->Lock);
    return result;
#endif
}

Result hwbp_disable_thread_propagation(void) {
    PHB_ENGINE_STATE engine = HBGetEngine();
    AcquireSRWLockExclusive(&engine->Lock);

    if (engine->PropagationVeh == NULL) {
        ReleaseSRWLockExclusive(&engine->Lock);
        return RESULT_OK;
    }

    if (engine->PendingCalls != 0) {
        ReleaseSRWLockExclusive(&engine->Lock);
        return RESULT_APP("thread propagation is currently busy");
    }

    Result result = HBSetProcessBreakpoint(engine->PropagationAddress, HB_PROPAGATION_POSITION, FALSE);
    if (RESULT_FAILED(result)) {
        HBSetProcessBreakpoint(engine->PropagationAddress, HB_PROPAGATION_POSITION, TRUE);
        ReleaseSRWLockExclusive(&engine->Lock);
        return result;
    }

    if (RemoveVectoredExceptionHandler(engine->PropagationVeh) == 0) {
        result = RESULT_WINAPI("RemoveVectoredExceptionHandler");
        HBSetProcessBreakpoint(engine->PropagationAddress, HB_PROPAGATION_POSITION, TRUE);
        ReleaseSRWLockExclusive(&engine->Lock);
        return result;
    }

    DWORD tls_index = engine->PendingTls;
    engine->PropagationAddress = NULL;
    engine->PropagationVeh = NULL;
    engine->PendingTls = TLS_OUT_OF_INDEXES;

    if (!TlsFree(tls_index)) {
        result = RESULT_WINAPI("TlsFree");
    } else {
        result = RESULT_OK;
    }

    ReleaseSRWLockExclusive(&engine->Lock);
    return result;
}

Result hwbp_hook(PVOID address, PVECTORED_EXCEPTION_HANDLER handler, HwbpHook *hook) {
    if (address == NULL || handler == NULL || hook == NULL || hook->active) {
        return RESULT_APP("invalid hardware-breakpoint hook parameters");
    }

    PHB_ENGINE_STATE engine = HBGetEngine();
    AcquireSRWLockExclusive(&engine->Lock);

    UINT position = 0;
    while (position < HB_USER_POSITION_COUNT && engine->Hooks[position].Address != NULL) position++;
    if (position == HB_USER_POSITION_COUNT) {
        ReleaseSRWLockExclusive(&engine->Lock);
        return RESULT_APP("no hardware-breakpoint hook slots are available");
    }

    DINFO("Hooking function at: %p | position: %u", address, position);
    PVOID veh_handle = AddVectoredExceptionHandler(1, handler);
    if (veh_handle == NULL) {
        Result result = RESULT_WINAPI("AddVectoredExceptionHandler");
        ReleaseSRWLockExclusive(&engine->Lock);
        return result;
    }

    Result result = HBSetProcessBreakpoint(address, position, TRUE);
    if (RESULT_FAILED(result)) {
        HBSetProcessBreakpoint(address, position, FALSE);
        RemoveVectoredExceptionHandler(veh_handle);
        ReleaseSRWLockExclusive(&engine->Lock);
        return result;
    }

    engine->NextGeneration++;
    if (engine->NextGeneration == 0) engine->NextGeneration++;

    PHB_HOOK_ENTRY entry = &engine->Hooks[position];
    entry->Address = address;
    entry->VehHandle = veh_handle;
    entry->Generation = engine->NextGeneration;

    hook->slot = position;
    hook->generation = entry->Generation;
    hook->active = TRUE;

    ReleaseSRWLockExclusive(&engine->Lock);
    return RESULT_OK;
}

static Result HBUnhookLocked(PHB_ENGINE_STATE engine, UINT position) {
    PHB_HOOK_ENTRY entry = &engine->Hooks[position];
    if (entry->Address == NULL || entry->VehHandle == NULL) {
        return RESULT_APP("hardware-breakpoint hook was not found");
    }

    Result result = HBSetProcessBreakpoint(entry->Address, position, FALSE);
    if (RESULT_FAILED(result)) {
        HBSetProcessBreakpoint(entry->Address, position, TRUE);
        return result;
    }

    if (RemoveVectoredExceptionHandler(entry->VehHandle) == 0) {
        result = RESULT_WINAPI("RemoveVectoredExceptionHandler");
        HBSetProcessBreakpoint(entry->Address, position, TRUE);
        return result;
    }

    mem_set(entry, 0, sizeof(*entry));
    return RESULT_OK;
}

Result hwbp_unhook(HwbpHook *hook) {
    if (hook == NULL) return RESULT_APP("invalid hardware-breakpoint hook handle");
    if (!hook->active) return RESULT_OK;
    if (hook->slot >= HB_USER_POSITION_COUNT) return RESULT_APP("invalid hardware-breakpoint hook slot");

    PHB_ENGINE_STATE engine = HBGetEngine();
    AcquireSRWLockExclusive(&engine->Lock);

    PHB_HOOK_ENTRY entry = &engine->Hooks[hook->slot];
    if (entry->Address == NULL || entry->Generation != hook->generation) {
        ReleaseSRWLockExclusive(&engine->Lock);
        return RESULT_APP("hardware-breakpoint hook handle is stale");
    }

    Result result = HBUnhookLocked(engine, hook->slot);
    if (!RESULT_FAILED(result)) mem_set(hook, 0, sizeof(*hook));
    ReleaseSRWLockExclusive(&engine->Lock);
    return result;
}

Result hwbp_shutdown(void) {
    Result result = hwbp_disable_thread_propagation();
    if (RESULT_FAILED(result)) {
        return result;
    }

    PHB_ENGINE_STATE engine = HBGetEngine();
    AcquireSRWLockExclusive(&engine->Lock);

    for (UINT position = 0; position < HB_USER_POSITION_COUNT; position++) {
        if (engine->Hooks[position].Address != NULL) {
            result = HBUnhookLocked(engine, position);
            if (RESULT_FAILED(result)) {
                break;
            }
        }
    }

    ReleaseSRWLockExclusive(&engine->Lock);
    return result;
}
