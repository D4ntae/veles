#pragma once

#include "loader_types.h"

#define INSTANCE_MAX_KEY_SIZE 128
#define INSTANCE_MAX_VALUE_SIZE (1024 * 1024)
#define INSTANCE_MAX_ENTRIES 1024

// Fixed-size, NUL-padded build settings available to every selected plugin.
#define INSTANCE_BUILD_MODE_KEY "build.mode"            // CHAR[8]: debug or release
#define INSTANCE_PAYLOAD_TYPE_KEY "build.payload_type"  // CHAR[16]: pe or shellcode

#define INSTANCE_ERROR_NOT_FOUND 1
#define INSTANCE_ERROR_BUFFER_TOO_SMALL 2

// Creates an encrypted store seeded with values contributed by the active build.
Result instance_create(OUT PInstance *instance);
void instance_destroy(IN OUT PInstance instance);

Result instance_get(IN const Instance *instance, IN const CHAR *key, OUT PVOID output, IN SIZE_T output_capacity, OUT OPTIONAL PSIZE_T output_size);
Result instance_get_exact(IN const Instance *instance, IN const CHAR *key, OUT PVOID output, IN SIZE_T expected_size);
Result instance_get_size(IN const Instance *instance, IN const CHAR *key, OUT PSIZE_T value_size);
// Upserts an owned encrypted copy. The key does not need a build-time declaration.
Result instance_set(IN OUT PInstance instance, IN const CHAR *key, IN const VOID *value, IN SIZE_T value_size);
Result instance_remove(IN OUT PInstance instance, IN const CHAR *key);
BOOL instance_contains(IN const Instance *instance, IN const CHAR *key);
