#include "Windows.h"
#include "arsenal/debuggerdetection.h"
#include "hook_context.h"
#include "config.h"
#include "loader_types.h"
#include "lib/winapi.h"
#include "lib/hooks.h"
#include "lib/log.h"

#if DEBUGGER_DETECTION == DEBUGGER_FLAGS

typedef struct _SYSTEM_KERNEL_DEBUGGER_INFORMATION {
    BOOLEAN DebuggerEnabled;
    BOOLEAN DebuggerNotPresent;
} SYSTEM_KERNEL_DEBUGGER_INFORMATION, *PSYSTEM_KERNEL_DEBUGGER_INFORMATION;

Result DebuggerDetected(PInstance inst) {
    (void)inst;

    if (GetPEB()->BeingDebugged) ExitProcess(0);

    NTSTATUS nt;
    SYSTEM_KERNEL_DEBUGGER_INFORMATION info;

    nt = NtQuerySystemInformation((SYSTEM_INFORMATION_CLASS)SystemKernelDebuggerInformation, &info, sizeof(info), NULL);

    if (nt != 0) return RESULT_NTAPI(nt, "NtQuerySystemInformation");

    if (info.DebuggerEnabled && !info.DebuggerNotPresent) ExitProcess(0);

    return RESULT_OK;
}
#else
Result DebuggerDetected(PInstance inst) {
    (void)inst;
    return RESULT_OK;
}
#endif

Result debugger_detection_hook(const HookContext *ctx) { return DebuggerDetected(ctx->instance); }
