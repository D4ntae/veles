#pragma once
#include "plugin_selection.h"
#include "loader_types.h"

#if VELES_PLUGIN_ARSENAL_VM_DETECTION
// Returns RESULT_OK when clean, exits when a VM is detected, or returns RESULT_APP when check setup fails.
Result DetectVirtualEnvironment(PInstance inst);
#else
static inline Result DetectVirtualEnvironment(PInstance inst) {
    (void)inst;
    return RESULT_OK;
}
#endif
