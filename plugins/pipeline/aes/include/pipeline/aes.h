#pragma once
#include "loader_types.h"

#define PIPELINE_AES_KEY "pipeline.aes.key"
#define PIPELINE_AES_LENGTH_SIZE 8
#define PIPELINE_AES_MAX_PADDING 15

Result decode_aes(IN PInstance inst, IN PBYTE input, IN SIZE_T input_len, OUT PBYTE *output, OUT SIZE_T *output_len);
