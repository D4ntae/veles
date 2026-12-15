#pragma once
#include "loader_types.h"

Result process(IN PInstance inst, IN PBYTE binary, IN SIZE_T bin_len, OUT PBYTE *entry_point, OUT PVOID *mapped_address, OUT SIZE_T *mapped_length);
