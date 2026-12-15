#pragma once

#include <windows.h>
#include "lib/result.h"

// Caller-owned token for one registered process-wide hardware breakpoint.
// Initialize to zero and do not modify fields while active.
typedef struct {
    UINT slot;
    ULONG generation;
    BOOL active;
} HwbpHook;

// Installs an execution breakpoint in the first available public debug-register
// slot. The address and handler are borrowed until hwbp_unhook() or shutdown.
Result hwbp_hook(PVOID address, PVECTORED_EXCEPTION_HANDLER handler, HwbpHook *hook);
Result hwbp_unhook(HwbpHook *hook);

// Applies all registered breakpoints, including the propagation breakpoint,
// to the calling thread. This is required for execution contexts such as
// thread-pool workers that can bypass NtCreateThreadEx propagation.
Result hwbp_apply_current_thread(void);

// Propagates registered breakpoints to threads created after setup.
Result hwbp_enable_thread_propagation(void);
Result hwbp_disable_thread_propagation(void);
Result hwbp_shutdown(void);
