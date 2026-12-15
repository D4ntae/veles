#pragma once

#include "plugin_selection.h"
#include "loader_types.h"

#if VELES_PLUGIN_ARSENAL_AMSI
Result RemoveAMSI(PInstance inst);
#else
static inline Result RemoveAMSI(PInstance inst) {
    (void)inst;
    return RESULT_OK;
}
#endif
