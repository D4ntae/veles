#pragma once

#include "plugin_selection.h"
#include "loader_types.h"

#if VELES_PLUGIN_ARSENAL_UNHOOKING
// Restores the .text section of the loaded ntdll from a pristine image so
// syscall stubs no longer contain third-party hooks.
Result UnhookNtdll(PInstance inst);
#else
static inline Result UnhookNtdll(PInstance inst) {
    (void)inst;
    return RESULT_OK;
}
#endif
