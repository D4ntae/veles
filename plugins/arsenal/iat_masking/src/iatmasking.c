#include "Windows.h"
#include "config.h"
#include "loader_types.h"
#include "arsenal/iatmasking.h"
#include "hook_context.h"
#include "lib/log.h"

#if defined(IAT_MASKING) && IAT_MASKING == IAT_MASKING_ENABLED

#ifndef IAT_MASKING_CALLS
#error "IAT_MASKING_CALLS must be defined when IAT_MASKING is enabled"
#endif

void iat_mask(void) {
    DINFO("Masking IAT...");
#ifdef __clang__
#pragma clang diagnostic push
#pragma clang diagnostic ignored "-Wdeprecated-declarations"
#endif
    IAT_MASKING_CALLS
#ifdef __clang__
#pragma clang diagnostic pop
#endif
}
#else
void iat_mask(void) { return; }

#endif  // IAT_MASKING == IAT_MASKING_ENABLED

Result iat_masking_initialize_hook(const HookContext *ctx) {
    (void)ctx;
    iat_mask();
    return RESULT_OK;
}
