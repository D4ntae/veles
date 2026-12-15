#include "Windows.h"
#include "tlhelp32.h"
#include "lib/cstdlib.h"
#include "lib/hooks.h"
#include "lib/log.h"
#include "lib/winapi.h"
#include "hwbp_internal.h"

Result HBApplyBreakpointToContext(PCONTEXT context, PVOID address, UINT position, BOOL enable) {
    if (context == NULL || address == NULL || position >= HB_DEBUG_REGISTER_COUNT) {
        return RESULT_APP("invalid hardware-breakpoint context parameters");
    }

    ULONG_PTR *debug_address = &context->Dr0 + position;
    const ULONG64 enable_mask = HB_DEBUG_ENABLE_MASK(position);

    if (enable) {
        if ((context->Dr7 & enable_mask) != 0 && *debug_address != 0 && (PVOID)*debug_address != address) {
            return RESULT_APP("hardware debug register is already in use");
        }

        *debug_address = (ULONG_PTR)address;
        context->Dr7 &= ~HB_DEBUG_CONTROL_MASK(position);
        context->Dr7 &= ~enable_mask;
        context->Dr7 |= 1ull << (2 * position);
    } else if ((PVOID)*debug_address == address) {
        context->Dr7 &= ~enable_mask;
        context->Dr7 &= ~HB_DEBUG_CONTROL_MASK(position);
        *debug_address = 0;
    }

    return RESULT_OK;
}

static Result HBUpdateThreadBreakpoint(HANDLE thread, PVOID address, UINT position, BOOL enable) {
    CONTEXT context;
    mem_set(&context, 0, sizeof(context));
    context.ContextFlags = CONTEXT_DEBUG_REGISTERS;

    NTSTATUS status = NtGetContextThread(thread, &context);
    if (status != 0) {
        return RESULT_NTAPI(status, "NtGetContextThread");
    }

    Result result = HBApplyBreakpointToContext(&context, address, position, enable);
    if (RESULT_FAILED(result)) {
        return result;
    }

    status = NtSetContextThread(thread, &context);
    if (status != 0) {
        return RESULT_NTAPI(status, "NtSetContextThread");
    }

    return RESULT_OK;
}

// Get/SetThreadContext cannot reliably update the calling thread. A helper
// thread must suspend it and perform the context update from the outside.
typedef struct _HB_CURRENT_THREAD_UPDATE {
    HANDLE Thread;
    PVOID Address;
    UINT Position;
    BOOL Enable;
    Result Result;
} HB_CURRENT_THREAD_UPDATE, *PHB_CURRENT_THREAD_UPDATE;

static DWORD WINAPI HBCurrentThreadUpdateWorker(PVOID parameter) {
    PHB_CURRENT_THREAD_UPDATE update = (PHB_CURRENT_THREAD_UPDATE)parameter;

    if (SuspendThread(update->Thread) == (DWORD)-1) {
        update->Result = RESULT_WINAPI("SuspendThread");
        return 0;
    }

    update->Result = HBUpdateThreadBreakpoint(update->Thread, update->Address, update->Position, update->Enable);
    if (ResumeThread(update->Thread) == (DWORD)-1 && !RESULT_FAILED(update->Result)) {
        update->Result = RESULT_WINAPI("ResumeThread");
    }
    return 0;
}

static Result HBUpdateCurrentThreadBreakpoint(HANDLE thread, PVOID address, UINT position, BOOL enable) {
    HB_CURRENT_THREAD_UPDATE update = {
        .Thread = thread,
        .Address = address,
        .Position = position,
        .Enable = enable,
        .Result = RESULT_APP("current-thread hardware-breakpoint update did not complete"),
    };

    PHB_ENGINE_STATE engine = HBGetEngine();
    BOOL suppress_propagation = engine->PropagationVeh != NULL && engine->PendingTls != TLS_OUT_OF_INDEXES;
    if (suppress_propagation) {
        if (TlsGetValue(engine->PendingTls) != NULL) {
            return RESULT_APP("cannot update the current thread during pending thread propagation");
        }
        if (!TlsSetValue(engine->PendingTls, HB_PROPAGATION_TLS_SUPPRESSED)) {
            return RESULT_WINAPI("TlsSetValue");
        }
    }

    HANDLE worker = CreateThread(NULL, 0, HBCurrentThreadUpdateWorker, &update, 0, NULL);
    DWORD creation_error = worker == NULL ? GetLastError() : ERROR_SUCCESS;

    if (suppress_propagation) {
        TlsSetValue(engine->PendingTls, NULL);
    }

    if (worker == NULL) {
        return RESULT_WINAPI(creation_error, "CreateThread");
    }

    DWORD wait = WaitForSingleObject(worker, INFINITE);
    Result result = update.Result;
    if (wait == WAIT_FAILED) {
        result = RESULT_WINAPI("WaitForSingleObject");
    }

    CloseHandle(worker);
    return result;
}

Result HBSetThreadBreakpoint(DWORD thread_id, PVOID address, UINT position, BOOL enable) {
    if (address == NULL || position >= HB_DEBUG_REGISTER_COUNT) {
        return RESULT_APP("invalid hardware-breakpoint parameters");
    }

    HANDLE thread = OpenThread(THREAD_GET_CONTEXT | THREAD_SET_CONTEXT | THREAD_SUSPEND_RESUME | THREAD_QUERY_INFORMATION, FALSE, thread_id);
    if (thread == NULL) {
        return RESULT_WINAPI("OpenThread");
    }

    BOOL suspended = FALSE;
    Result result;

    if (thread_id == xGetCurrentThreadId()) {
        result = HBUpdateCurrentThreadBreakpoint(thread, address, position, enable);
    } else {
        if (SuspendThread(thread) == (DWORD)-1) {
            result = RESULT_WINAPI("SuspendThread");
            CloseHandle(thread);
            return result;
        }
        suspended = TRUE;
        result = HBUpdateThreadBreakpoint(thread, address, position, enable);
    }

    if (suspended && ResumeThread(thread) == (DWORD)-1 && !RESULT_FAILED(result)) {
        result = RESULT_WINAPI("ResumeThread");
    }

    CloseHandle(thread);
    return result;
}

Result HBSetProcessBreakpoint(PVOID address, UINT position, BOOL enable) {
    if (address == NULL || position >= HB_DEBUG_REGISTER_COUNT) {
        return RESULT_APP("invalid process hardware-breakpoint parameters");
    }

    const DWORD process_id = xGetCurrentProcessId();
    HANDLE snapshot = CreateToolhelp32Snapshot(TH32CS_SNAPTHREAD, 0);
    if (snapshot == INVALID_HANDLE_VALUE) {
        return RESULT_WINAPI("CreateToolhelp32Snapshot");
    }

    THREADENTRY32 entry;
    mem_set(&entry, 0, sizeof(entry));
    entry.dwSize = sizeof(entry);

    if (!Thread32First(snapshot, &entry)) {
        Result result = RESULT_WINAPI("Thread32First");
        CloseHandle(snapshot);
        return result;
    }

    Result result = RESULT_OK;
    BOOL found = FALSE;

    do {
        if (entry.dwSize >= FIELD_OFFSET(THREADENTRY32, th32OwnerProcessID) + sizeof(entry.th32OwnerProcessID) && entry.th32OwnerProcessID == process_id) {
            found = TRUE;
            Result thread_result = HBSetThreadBreakpoint(entry.th32ThreadID, address, position, enable);
            if (RESULT_FAILED(thread_result)) {
                if (!RESULT_FAILED(result)) {
                    result = thread_result;
                }
            } else {
                DSUCC("Hardware breakpoint updated on thread: %d", entry.th32ThreadID);
            }
        }
        entry.dwSize = sizeof(entry);
    } while (Thread32Next(snapshot, &entry));

    DWORD enumeration_error = GetLastError();
    if (enumeration_error != ERROR_NO_MORE_FILES && !RESULT_FAILED(result)) {
        result = RESULT_WINAPI(enumeration_error, "Thread32Next");
    }

    CloseHandle(snapshot);
    if (!found && !RESULT_FAILED(result)) {
        return RESULT_WINAPI(ERROR_NOT_FOUND, "Thread32First");
    }
    return result;
}

Result HBApplyEngineToThreadLocked(PHB_ENGINE_STATE engine, HANDLE thread) {
    if (engine == NULL || thread == NULL) {
        return RESULT_APP("invalid hardware-breakpoint engine context");
    }

    CONTEXT context;
    mem_set(&context, 0, sizeof(context));
    context.ContextFlags = CONTEXT_DEBUG_REGISTERS;

    NTSTATUS status = NtGetContextThread(thread, &context);
    if (status != 0) {
        return RESULT_NTAPI(status, "NtGetContextThread");
    }

    Result result = RESULT_OK;
    if (engine->PropagationVeh != NULL) {
        result = HBApplyBreakpointToContext(&context, engine->PropagationAddress, HB_PROPAGATION_POSITION, TRUE);
    }

    for (UINT position = 0; !RESULT_FAILED(result) && position < HB_USER_POSITION_COUNT; position++) {
        if (engine->Hooks[position].Address != NULL) {
            result = HBApplyBreakpointToContext(&context, engine->Hooks[position].Address, position, TRUE);
        }
    }

    if (RESULT_FAILED(result)) {
        return result;
    }

    status = NtSetContextThread(thread, &context);
    if (status != 0) {
        return RESULT_NTAPI(status, "NtSetContextThread");
    }

    return RESULT_OK;
}
