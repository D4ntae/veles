#include "process.h"

// Implemented by the selected processor plugin.
Result process_impl(IN PInstance inst, IN PBYTE binary, IN SIZE_T bin_len, OUT PBYTE *entry_point, OUT PVOID *mapped_address, OUT SIZE_T *mapped_length);

Result process(IN PInstance inst, IN PBYTE binary, IN SIZE_T bin_len, OUT PBYTE *entry_point, OUT PVOID *mapped_address, OUT SIZE_T *mapped_length) {
    if (!entry_point || !mapped_address || !mapped_length) return RESULT_APP("invalid process outputs");
    *entry_point = NULL;
    *mapped_address = NULL;
    *mapped_length = 0;
    Result result = process_impl(inst, binary, bin_len, entry_point, mapped_address, mapped_length);
    if (RESULT_FAILED(result)) {
        *entry_point = NULL;
        *mapped_address = NULL;
        *mapped_length = 0;
    }
    return result;
}
