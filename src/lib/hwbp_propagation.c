#include "Windows.h"
#include "lib/cstdlib.h"
#include "lib/hooks.h"
#include "lib/log.h"
#include "lib/winapi.h"
#include "hwbp_internal.h"

#if defined(__x86_64__) || defined(_M_X64)

NTSYSAPI NTSTATUS NTAPI NtCompareObjects(HANDLE first, HANDLE second);

typedef struct _HB_PENDING_THREAD {
    PHANDLE ThreadHandleOut;
    PVOID ReturnAddress;
    BOOL ResumeOnReturn;
} HB_PENDING_THREAD, *PHB_PENDING_THREAD;

static VOID HBRestorePropagationBreakpoint(PHB_ENGINE_STATE engine, PHB_PENDING_THREAD pending, PCONTEXT context) {
    Result result = HBApplyBreakpointToContext(context, pending->ReturnAddress, HB_PROPAGATION_POSITION, FALSE);
    if (!RESULT_FAILED(result)) {
        result = HBApplyBreakpointToContext(context, engine->PropagationAddress, HB_PROPAGATION_POSITION, TRUE);
    }

    if (RESULT_FAILED(result)) {
        DLOG_RESULT(result, "restore NtCreateThreadEx breakpoint");
    }
}

static VOID HBLogThreadDebugRegisters(HANDLE thread) {
    CONTEXT context;
    mem_set(&context, 0, sizeof(context));
    context.ContextFlags = CONTEXT_DEBUG_REGISTERS;

    NTSTATUS status = NtGetContextThread(thread, &context);
    if (status != 0) {
        DLOG_RESULT(RESULT_NTAPI(status, "NtGetContextThread"), "inspect propagated thread debug registers");
        return;
    }

    DINFO("Propagated thread %p debug registers: DR0=%p DR1=%p DR2=%p DR3=%p DR7=0x%I64X", thread, (PVOID)(ULONG_PTR)context.Dr0, (PVOID)(ULONG_PTR)context.Dr1, (PVOID)(ULONG_PTR)context.Dr2, (PVOID)(ULONG_PTR)context.Dr3, context.Dr7);
}

static VOID HBFinishThreadCreation(PHB_ENGINE_STATE engine, PHB_PENDING_THREAD pending, PEXCEPTION_POINTERS exception) {
    DINFO("NtCreateThreadEx return breakpoint reached on creator thread %lu at %p", xGetCurrentThreadId(), (PVOID)RIP(exception));

    HBRestorePropagationBreakpoint(engine, pending, exception->ContextRecord);

    NTSTATUS creation_status = (NTSTATUS)exception->ContextRecord->Rax;
    HANDLE thread = NULL;
    if (creation_status >= 0 && pending->ThreadHandleOut != NULL) {
        thread = *pending->ThreadHandleOut;
    }

    DINFO("NtCreateThreadEx completed: status=0x%08lX output=%p thread=%p resume=%lu", (ULONG)creation_status, pending->ThreadHandleOut, thread, (ULONG)pending->ResumeOnReturn);

    if (thread != NULL) {
        Result result = HBApplyEngineToThreadLocked(engine, thread);
        if (RESULT_FAILED(result)) {
            DLOG_RESULT(result, "propagate hardware breakpoints");
        } else {
            DSUCC("Applied hardware breakpoints to new thread handle %p", thread);
            HBLogThreadDebugRegisters(thread);
        }

        if (pending->ResumeOnReturn && ResumeThread(thread) == (DWORD)-1) {
            result = RESULT_WINAPI("ResumeThread");
            DLOG_RESULT(result, "resume propagated thread");
        }
    } else if (creation_status >= 0) {
        DWARN("NtCreateThreadEx succeeded but returned no thread handle");
    }

    TlsSetValue(engine->PendingTls, NULL);
    InterlockedDecrement(&engine->PendingCalls);
    HeapFree(GetProcessHeap(), 0, pending);
    CONTINUE_EXECUTION(exception->ContextRecord);
}

static BOOL HBTargetsCurrentProcess(HANDLE process) { return process == xGetCurrentProcess() || NtCompareObjects(process, xGetCurrentProcess()) == 0; }

static BOOL HBBeginThreadCreation(PHB_ENGINE_STATE engine, PEXCEPTION_POINTERS exception) {
    HANDLE target_process = (HANDLE)ARG4(exception);
    PHANDLE thread_handle_out = (PHANDLE)(ULONG_PTR)ARG1(exception);
    ULONG create_flags = (ULONG)(ULONG_PTR)ARG7(exception);
    PVOID return_address = *(PVOID *)exception->ContextRecord->Rsp;

    DINFO("NtCreateThreadEx entry on creator thread %lu: process=%p output=%p flags=0x%08lX return=%p", xGetCurrentThreadId(), target_process, thread_handle_out, create_flags, return_address);

    if (!HBTargetsCurrentProcess(target_process)) {
        DINFO("Skipping NtCreateThreadEx propagation for non-current process handle %p", target_process);
        return FALSE;
    }
    if (thread_handle_out == NULL) {
        DWARN("Skipping NtCreateThreadEx propagation because the output handle pointer is null");
        return FALSE;
    }
    if (return_address == NULL) {
        DWARN("Skipping NtCreateThreadEx propagation because the return address is null");
        return FALSE;
    }

    PHB_PENDING_THREAD pending = (PHB_PENDING_THREAD)HeapAlloc(GetProcessHeap(), HEAP_ZERO_MEMORY, sizeof(HB_PENDING_THREAD));
    if (pending == NULL) {
        Result result = RESULT_APP("failed to allocate thread propagation context");
        DLOG_RESULT(result, "propagate hardware breakpoints");
        (void)result;
        return FALSE;
    }

    pending->ThreadHandleOut = thread_handle_out;
    pending->ReturnAddress = return_address;
    pending->ResumeOnReturn = (create_flags & THREAD_CREATE_FLAGS_CREATE_SUSPENDED) == 0;

    Result result = HBApplyBreakpointToContext(exception->ContextRecord, engine->PropagationAddress, HB_PROPAGATION_POSITION, FALSE);
    if (!RESULT_FAILED(result)) {
        result = HBApplyBreakpointToContext(exception->ContextRecord, return_address, HB_PROPAGATION_POSITION, TRUE);
    }
    if (RESULT_FAILED(result)) {
        HeapFree(GetProcessHeap(), 0, pending);
        DLOG_RESULT(result, "set NtCreateThreadEx return breakpoint");
        return FALSE;
    }

    if (!TlsSetValue(engine->PendingTls, pending)) {
        DWORD error = GetLastError();
        HBApplyBreakpointToContext(exception->ContextRecord, return_address, HB_PROPAGATION_POSITION, FALSE);
        HBApplyBreakpointToContext(exception->ContextRecord, engine->PropagationAddress, HB_PROPAGATION_POSITION, TRUE);
        HeapFree(GetProcessHeap(), 0, pending);
        DLOG_RESULT(RESULT_WINAPI(error, "TlsSetValue"), "store thread propagation context");
        (void)error;
        return FALSE;
    }

    InterlockedIncrement(&engine->PendingCalls);

    ARG2(exception) |= THREAD_GET_CONTEXT | THREAD_SET_CONTEXT | THREAD_SUSPEND_RESUME | THREAD_QUERY_INFORMATION;
    ARG7(exception) = (PVOID)(ULONG_PTR)(create_flags | THREAD_CREATE_FLAGS_CREATE_SUSPENDED);

    DINFO("Armed NtCreateThreadEx return breakpoint at %p; desired access=0x%08lX forced flags=0x%08lX", return_address, (ULONG)(ULONG_PTR)ARG2(exception), (ULONG)(ULONG_PTR)ARG7(exception));
    return TRUE;
}

LONG CALLBACK HBPropagationHandler(PEXCEPTION_POINTERS exception) {
    if (exception == NULL || exception->ContextRecord == NULL || exception->ExceptionRecord == NULL || EXCEPTION_CODE(exception) != STATUS_SINGLE_STEP) {
        return EXCEPTION_CONTINUE_SEARCH;
    }

    PHB_ENGINE_STATE engine = HBGetEngine();

    // HBSetThreadBreakpoint uses a helper to update the calling thread. The
    // helper must be created without entering propagation because the caller
    // can be holding engine->Lock exclusively.
    if (engine->PropagationVeh != NULL && (PVOID)RIP(exception) == engine->PropagationAddress && TlsGetValue(engine->PendingTls) == HB_PROPAGATION_TLS_SUPPRESSED) {
        DINFO("Suppressing NtCreateThreadEx propagation for internal helper on thread %lu", xGetCurrentThreadId());
        CONTINUE_EXECUTION(exception->ContextRecord);
        return EXCEPTION_CONTINUE_EXECUTION;
    }

    AcquireSRWLockShared(&engine->Lock);

    PHB_PENDING_THREAD pending = (PHB_PENDING_THREAD)TlsGetValue(engine->PendingTls);
    if (pending != NULL && (PVOID)RIP(exception) == pending->ReturnAddress) {
        HBFinishThreadCreation(engine, pending, exception);
        ReleaseSRWLockShared(&engine->Lock);
        return EXCEPTION_CONTINUE_EXECUTION;
    }

    if (pending == NULL && engine->PropagationVeh != NULL && (PVOID)RIP(exception) == engine->PropagationAddress) {
        HBBeginThreadCreation(engine, exception);
        CONTINUE_EXECUTION(exception->ContextRecord);
        ReleaseSRWLockShared(&engine->Lock);
        return EXCEPTION_CONTINUE_EXECUTION;
    }

    ReleaseSRWLockShared(&engine->Lock);
    return EXCEPTION_CONTINUE_SEARCH;
}

#else

LONG CALLBACK HBPropagationHandler(PEXCEPTION_POINTERS exception) {
    (void)exception;
    return EXCEPTION_CONTINUE_SEARCH;
}

#endif
