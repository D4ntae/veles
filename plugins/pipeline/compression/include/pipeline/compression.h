#pragma once
#include "loader_types.h"

// Artifact framing shared by the build-time encoder (plugin.py) and the
// runtime decoder:
//   [u64 little-endian original size]
//   [u64 little-endian codec-body size]
//   [codec body]
// The body size makes the frame self-delimiting and the original size drives
// allocation and verifies the restored payload length.
#define COMPRESSION_HEADER_SIZE 16
#define COMPRESSION_MAX_DECOMPRESSED_SIZE (512ULL * 1024ULL * 1024ULL)

Result decode_compression(IN PInstance inst, IN PBYTE input, IN SIZE_T input_len, OUT PBYTE *output, OUT SIZE_T *output_len);
