#pragma once

#include "plugin_selection.h"
#include "loader_types.h"

#if VELES_PLUGIN_ARSENAL_ETW
Result RemoveETW(PInstance inst);
#else
static inline Result RemoveETW(PInstance inst) {
    (void)inst;
    return RESULT_OK;
}
#endif
