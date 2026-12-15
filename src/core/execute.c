#include "loader_types.h"
#include "execute.h"

// Implemented by the selected injection plugin.
Result execute_impl(IN PInstance inst, IN PVOID entry_point);

Result execute(IN PInstance inst, IN PVOID entry_point) { return execute_impl(inst, entry_point); }
