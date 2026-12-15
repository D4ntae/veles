#pragma once
#include "plugin_selection.h"
#include "lib/result.h"

#if VELES_PLUGIN_ARSENAL_SLEEP
Result xSleep(unsigned long long n);
#else
static inline Result xSleep(unsigned long long n) {
    (void)n;
    return RESULT_OK;
}
#endif
