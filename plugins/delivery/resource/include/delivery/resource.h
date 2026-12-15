#pragma once
#include "loader_types.h"

#define DELIVERY_RESOURCE_ID_KEY "delivery.resource_id"

Result fetch_impl(IN PInstance inst, OUT PBYTE *binary, OUT SIZE_T *bin_len);
void delivery_cleanup(IN PInstance inst, IN PBYTE binary, IN SIZE_T bin_len);
