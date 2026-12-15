#pragma once
#include "loader_types.h"

Result fetch(IN PInstance inst, IN OUT PBYTE *binary, IN OUT PSIZE_T bin_len);
void fetch_cleanup(IN PInstance inst, IN PBYTE binary, IN SIZE_T bin_len);
