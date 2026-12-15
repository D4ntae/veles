#include "loader_types.h"
#include "fetch.h"

// Implemented by the selected delivery plugin.
void delivery_cleanup(IN PInstance inst, IN PBYTE binary, IN SIZE_T bin_len);

void fetch_cleanup(IN PInstance inst, IN PBYTE binary, IN SIZE_T bin_len) { delivery_cleanup(inst, binary, bin_len); }
