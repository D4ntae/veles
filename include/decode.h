#pragma once
#include "loader_types.h"

// Pipeline stages may decode in place by returning input. Any different output
// pointer must be the base of a HeapAlloc allocation and transfers ownership to
// the pipeline. On failure, stages must leave output NULL or transfer it likewise.
Result decode(IN PInstance inst, IN PBYTE input, IN SIZE_T input_len, OUT PBYTE *output, OUT SIZE_T *output_len);
void decode_cleanup(IN PBYTE input, IN PBYTE output);
