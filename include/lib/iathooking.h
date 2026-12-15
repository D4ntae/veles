#pragma once

#include <windows.h>
#include "lib/result.h"

// Caller-owned state for one installed IAT replacement. Initialize to zero and
// keep it alive until iat_unhook() or process exit.
typedef struct {
    PVOID *slot;
    PVOID original;
    PVOID replacement;
    BOOL active;
} IatHook;

Result iat_hook_by_hash(HMODULE module, unsigned long long module_hash, unsigned long long function_hash, PVOID replacement, IatHook *hook);
Result iat_hook(HMODULE module, const char *module_name, const char *function_name, PVOID replacement, IatHook *hook);
Result iat_unhook(IatHook *hook);
