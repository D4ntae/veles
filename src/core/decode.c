#include "loader_types.h"
#include "decode.h"
#include "pipeline_stages.h"
#include "lib/hooks.h"
#include "lib/log.h"

static void free_owned_buffer(PBYTE buffer, BOOL owned) {
    if (owned && buffer != NULL) HeapFree(GetProcessHeap(), 0, buffer);
}

Result decode(IN PInstance inst, IN PBYTE input, IN SIZE_T input_len, OUT PBYTE *output, OUT SIZE_T *output_len) {
    if (!inst || !input || !output || !output_len) {
        return RESULT_APP("invalid decode parameters");
    }

    PBYTE current = input;
    SIZE_T current_len = input_len;
    BOOL current_owned = FALSE;

    *output = NULL;
    *output_len = 0;

    for (SIZE_T i = 0; i < PIPELINE_STAGE_COUNT; i++) {
        PBYTE next = NULL;
        SIZE_T next_len = 0;
        Result r = PIPELINE_STAGES[i](inst, current, current_len, &next, &next_len);
        if (RESULT_FAILED(r)) {
            if (next != NULL && next != current) HeapFree(GetProcessHeap(), 0, next);
            free_owned_buffer(current, current_owned);
            return r;
        }
        if (next == NULL) {
            free_owned_buffer(current, current_owned);
            return RESULT_APP("pipeline stage returned a null buffer");
        }

        if (next != current) {
            free_owned_buffer(current, current_owned);
            current_owned = TRUE;
        }
        current = next;
        current_len = next_len;
    }

    *output = current;
    *output_len = current_len;
    DINFO("decode: %I64u bytes through %d stage(s)", (unsigned long long)*output_len, (int)PIPELINE_STAGE_COUNT);
    return RESULT_OK;
}

void decode_cleanup(IN PBYTE input, IN PBYTE output) {
    if (output != NULL && output != input) HeapFree(GetProcessHeap(), 0, output);
}
