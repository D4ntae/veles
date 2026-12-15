#include "loader_types.h"
#include "fetch.h"

// Implemented by the selected delivery plugin.
Result fetch_impl(IN PInstance inst, OUT PBYTE *binary, OUT SIZE_T *bin_len);

Result fetch(IN PInstance inst, OUT PBYTE *binary, OUT SIZE_T *bin_len) { return fetch_impl(inst, binary, bin_len); }
