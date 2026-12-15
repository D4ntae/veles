#pragma once

#include "loader_types.h"

/* Fields become available as stages succeed. Binary data is borrowed and
 * valid only until its hook returns; after_process sees decoded input.
 * mapped_address/mapped_length describe memory owned by the processor.
 */
typedef struct {
    PInstance instance;
    PBYTE binary;
    SIZE_T binary_length;
    PBYTE entry_point;
    PVOID mapped_address;
    SIZE_T mapped_length;
} HookContext;
