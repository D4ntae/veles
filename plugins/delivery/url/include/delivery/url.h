#pragma once
#include "loader_types.h"

#define DELIVERY_URL_KEY "delivery.url"
#define DELIVERY_URL_SIZE 256

Result fetch_impl(IN PInstance inst, OUT PBYTE *binary, OUT SIZE_T *bin_len);
void delivery_cleanup(IN PInstance inst, IN PBYTE binary, IN SIZE_T bin_len);
