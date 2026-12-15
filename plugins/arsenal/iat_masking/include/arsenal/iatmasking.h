#pragma once

#include "plugin_selection.h"

#if VELES_PLUGIN_ARSENAL_IAT_MASKING
void iat_mask(void);
#else
static inline void iat_mask(void) {}
#endif
