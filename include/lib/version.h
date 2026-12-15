#pragma once

// Source API version for core and build-time plugins.
// Increment the major component for incompatible public C API changes.
#define LIB_API_VERSION_MAJOR 1
#define LIB_API_VERSION_MINOR 0
#define LIB_API_VERSION ((LIB_API_VERSION_MAJOR << 16) | LIB_API_VERSION_MINOR)

#define LIB_HAS_RESULT_API 1
#define LIB_HAS_DEBUG_LOG_API 1
#define LIB_HAS_IAT_HOOK_HANDLES 1
#define LIB_HAS_HWBP_HOOK_HANDLES 1
