#pragma once
#include "loader_types.h"

#define DELIVERY_PDF_KEY "delivery.pdf"
#define DELIVERY_PDF_SIZE 256

Result fetch_impl(IN PInstance inst, OUT PBYTE *binary, OUT SIZE_T *bin_len);
void delivery_cleanup(IN PInstance inst, IN PBYTE binary, IN SIZE_T bin_len);
