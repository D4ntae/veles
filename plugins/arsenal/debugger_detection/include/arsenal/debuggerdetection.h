#pragma once
#include "plugin_selection.h"
#include "loader_types.h"

#if VELES_PLUGIN_ARSENAL_DEBUGGER_DETECTION
// Returns RESULT_OK when clean, exits when a debugger is found, or returns RESULT_NTAPI when the check fails.
Result DebuggerDetected(PInstance inst);
#else
static inline Result DebuggerDetected(PInstance inst) {
    (void)inst;
    return RESULT_OK;
}
#endif
