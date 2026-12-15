#include "Windows.h"
#include <bcrypt.h>
#include "instance.h"
#include "instance_seed.h"
#include "lib/aes.h"
#include "lib/cstdlib.h"

#pragma comment(lib, "bcrypt.lib")

typedef struct {
    PCHAR key;
    SIZE_T key_size;
    PBYTE ciphertext;
    SIZE_T ciphertext_size;
    SIZE_T value_size;
    BYTE iv[AES_BLOCK_SIZE];
} InstanceEntry;

struct Instance {
    InstanceEntry *entries;
    SIZE_T count;
    SIZE_T capacity;
    SRWLOCK lock;
};

static Result instance_error(ULONG code, const CHAR *message) { return (Result){STATUS_APP, code, RESULT_DEBUG_MESSAGE(message)}; }

static void secure_clear(PVOID value, SIZE_T size) {
    if (value && size) RtlSecureZeroMemory(value, size);
}

static BOOL valid_key(const CHAR *key, PSIZE_T key_size) {
    SIZE_T size = 0;
    if (!key) return FALSE;
    while (key[size]) {
        CHAR c = key[size];
        if (size >= INSTANCE_MAX_KEY_SIZE) return FALSE;
        if (!((c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') || (c >= '0' && c <= '9') || c == '.' || c == '_' || c == '-')) {
            return FALSE;
        }
        size++;
    }
    if (size == 0) return FALSE;
    if (key_size) *key_size = size;
    return TRUE;
}

static SIZE_T find_entry(const Instance *instance, const CHAR *key) {
    for (SIZE_T i = 0; i < instance->count; i++) {
        if (str_cmp(instance->entries[i].key, key) == 0) return i;
    }
    return instance->count;
}

static void free_entry(InstanceEntry *entry) {
    HANDLE heap = GetProcessHeap();
    if (entry->key) {
        secure_clear(entry->key, entry->key_size);
        HeapFree(heap, 0, entry->key);
    }
    if (entry->ciphertext) {
        secure_clear(entry->ciphertext, entry->ciphertext_size);
        HeapFree(heap, 0, entry->ciphertext);
    }
    mem_set(entry, 0, sizeof(*entry));
}

static Result copy_key(const CHAR *key, SIZE_T key_size, PCHAR *copy) {
    PCHAR result = (PCHAR)HeapAlloc(GetProcessHeap(), 0, key_size + 1);
    if (!result) return RESULT_APP("failed to allocate instance key");
    mem_cpy(result, key, key_size);
    result[key_size] = 0;
    *copy = result;
    return RESULT_OK;
}

static Result encrypt_value(const VOID *value, SIZE_T value_size, PBYTE *ciphertext, PSIZE_T ciphertext_size, BYTE iv[AES_BLOCK_SIZE]) {
    if (value_size > INSTANCE_MAX_VALUE_SIZE || (value_size && !value)) {
        return RESULT_APP("invalid instance value");
    }
    if (!BCRYPT_SUCCESS(BCryptGenRandom(NULL, iv, AES_BLOCK_SIZE, BCRYPT_USE_SYSTEM_PREFERRED_RNG))) {
        return RESULT_APP("instance IV generation failed");
    }

    SIZE_T padded_size = value_size ? ((value_size + AES_BLOCK_SIZE - 1) / AES_BLOCK_SIZE) * AES_BLOCK_SIZE : AES_BLOCK_SIZE;
    PBYTE encrypted = (PBYTE)HeapAlloc(GetProcessHeap(), HEAP_ZERO_MEMORY, padded_size);
    if (!encrypted) return RESULT_APP("failed to allocate encrypted instance value");
    if (value_size) mem_cpy(encrypted, value, value_size);

    AES_CTX ctx;
    Result result = aes_init(&ctx, INSTANCE_SEED_KEY, iv);
    if (!RESULT_FAILED(result)) result = aes_encrypt(&ctx, encrypted, padded_size);
    secure_clear(&ctx, sizeof(ctx));
    if (RESULT_FAILED(result)) {
        secure_clear(encrypted, padded_size);
        HeapFree(GetProcessHeap(), 0, encrypted);
        return result;
    }

    *ciphertext = encrypted;
    *ciphertext_size = padded_size;
    return RESULT_OK;
}

static Result grow_entries(PInstance instance) {
    if (instance->count >= INSTANCE_MAX_ENTRIES) return RESULT_APP("instance entry limit reached");
    if (instance->count < instance->capacity) return RESULT_OK;

    SIZE_T capacity = instance->capacity ? instance->capacity * 2 : 8;
    if (capacity > INSTANCE_MAX_ENTRIES) capacity = INSTANCE_MAX_ENTRIES;
    SIZE_T bytes = capacity * sizeof(InstanceEntry);
    InstanceEntry *entries;
    if (instance->entries) {
        entries = (InstanceEntry *)HeapReAlloc(GetProcessHeap(), HEAP_ZERO_MEMORY, instance->entries, bytes);
    } else {
        entries = (InstanceEntry *)HeapAlloc(GetProcessHeap(), HEAP_ZERO_MEMORY, bytes);
    }
    if (!entries) return RESULT_APP("failed to grow instance store");
    instance->entries = entries;
    instance->capacity = capacity;
    return RESULT_OK;
}

static Result append_seed(PInstance instance, const GeneratedInstanceSeed *seed) {
    if (seed->key_offset > INSTANCE_SEED_KEYS_SIZE || seed->key_size >= INSTANCE_SEED_KEYS_SIZE - seed->key_offset || seed->data_offset > INSTANCE_SEED_DATA_SIZE || seed->ciphertext_size > INSTANCE_SEED_DATA_SIZE - seed->data_offset || seed->value_size > INSTANCE_MAX_VALUE_SIZE || seed->value_size > seed->ciphertext_size || seed->ciphertext_size == 0 || seed->ciphertext_size % AES_BLOCK_SIZE != 0) {
        return RESULT_APP("invalid generated instance seed");
    }

    const CHAR *key = (const CHAR *)(INSTANCE_SEED_KEYS + seed->key_offset);
    if (key[seed->key_size] != 0) return RESULT_APP("unterminated generated instance key");
    SIZE_T key_size = 0;
    if (!valid_key(key, &key_size) || key_size != seed->key_size) {
        return RESULT_APP("invalid generated instance key");
    }
    if (find_entry(instance, key) != instance->count) {
        return RESULT_APP("duplicate generated instance key");
    }

    Result result = grow_entries(instance);
    if (RESULT_FAILED(result)) return result;
    InstanceEntry *entry = &instance->entries[instance->count];
    result = copy_key(key, key_size, &entry->key);
    if (RESULT_FAILED(result)) return result;

    entry->ciphertext = (PBYTE)HeapAlloc(GetProcessHeap(), 0, seed->ciphertext_size);
    if (!entry->ciphertext) {
        free_entry(entry);
        return RESULT_APP("failed to allocate instance seed value");
    }
    mem_cpy(entry->ciphertext, INSTANCE_SEED_DATA + seed->data_offset, seed->ciphertext_size);
    mem_cpy(entry->iv, seed->iv, AES_BLOCK_SIZE);
    entry->key_size = key_size;
    entry->value_size = seed->value_size;
    entry->ciphertext_size = seed->ciphertext_size;
    instance->count++;
    return RESULT_OK;
}

Result instance_create(PInstance *output) {
    if (!output) return RESULT_APP("invalid instance output");
    *output = NULL;
    PInstance instance = (PInstance)HeapAlloc(GetProcessHeap(), HEAP_ZERO_MEMORY, sizeof(Instance));
    if (!instance) return RESULT_APP("failed to allocate instance");
    InitializeSRWLock(&instance->lock);

    for (SIZE_T i = 0; i < INSTANCE_SEED_COUNT; i++) {
        Result result = append_seed(instance, &INSTANCE_SEEDS[i]);
        if (RESULT_FAILED(result)) {
            instance_destroy(instance);
            return result;
        }
    }
    *output = instance;
    return RESULT_OK;
}

void instance_destroy(PInstance instance) {
    if (!instance) return;
    AcquireSRWLockExclusive(&instance->lock);
    for (SIZE_T i = 0; i < instance->count; i++) free_entry(&instance->entries[i]);
    if (instance->entries) {
        secure_clear(instance->entries, instance->capacity * sizeof(InstanceEntry));
        HeapFree(GetProcessHeap(), 0, instance->entries);
    }
    instance->entries = NULL;
    instance->count = 0;
    instance->capacity = 0;
    ReleaseSRWLockExclusive(&instance->lock);
    secure_clear(instance, sizeof(*instance));
    HeapFree(GetProcessHeap(), 0, instance);
}

Result instance_get(const Instance *instance, const CHAR *key, PVOID output, SIZE_T output_capacity, PSIZE_T output_size) {
    if (!instance || !valid_key(key, NULL)) return RESULT_APP("invalid instance get parameters");

    Instance *mutable_instance = (Instance *)instance;
    AcquireSRWLockShared(&mutable_instance->lock);
    SIZE_T index = find_entry(instance, key);
    if (index == instance->count) {
        ReleaseSRWLockShared(&mutable_instance->lock);
        return instance_error(INSTANCE_ERROR_NOT_FOUND, "instance key not found");
    }
    const InstanceEntry *entry = &instance->entries[index];
    SIZE_T value_size = entry->value_size;
    SIZE_T encrypted_size = entry->ciphertext_size;
    if (output_size) *output_size = value_size;
    if (output_capacity < value_size || (value_size && !output)) {
        ReleaseSRWLockShared(&mutable_instance->lock);
        return instance_error(INSTANCE_ERROR_BUFFER_TOO_SMALL, "instance output buffer is too small");
    }

    PBYTE temporary = (PBYTE)HeapAlloc(GetProcessHeap(), 0, encrypted_size);
    if (!temporary) {
        ReleaseSRWLockShared(&mutable_instance->lock);
        return RESULT_APP("failed to allocate instance plaintext buffer");
    }
    BYTE iv[AES_BLOCK_SIZE];
    mem_cpy(temporary, entry->ciphertext, encrypted_size);
    mem_cpy(iv, entry->iv, sizeof(iv));
    ReleaseSRWLockShared(&mutable_instance->lock);

    AES_CTX ctx;
    Result result = aes_init(&ctx, INSTANCE_SEED_KEY, iv);
    if (!RESULT_FAILED(result)) result = aes_decrypt(&ctx, temporary, encrypted_size);
    if (!RESULT_FAILED(result) && value_size) mem_cpy(output, temporary, value_size);
    secure_clear(&ctx, sizeof(ctx));
    secure_clear(iv, sizeof(iv));
    secure_clear(temporary, encrypted_size);
    HeapFree(GetProcessHeap(), 0, temporary);
    return result;
}

Result instance_get_exact(const Instance *instance, const CHAR *key, PVOID output, SIZE_T expected_size) {
    SIZE_T actual_size = 0;
    Result result = instance_get(instance, key, output, expected_size, &actual_size);
    if (!RESULT_FAILED(result) && actual_size != expected_size) {
        if (output && expected_size) secure_clear(output, expected_size);
        return RESULT_APP("instance value has unexpected size");
    }
    return result;
}

Result instance_get_size(const Instance *instance, const CHAR *key, PSIZE_T value_size) {
    if (!instance || !value_size || !valid_key(key, NULL)) return RESULT_APP("invalid instance size parameters");
    Instance *mutable_instance = (Instance *)instance;
    AcquireSRWLockShared(&mutable_instance->lock);
    SIZE_T index = find_entry(instance, key);
    if (index == instance->count) {
        ReleaseSRWLockShared(&mutable_instance->lock);
        return instance_error(INSTANCE_ERROR_NOT_FOUND, "instance key not found");
    }
    *value_size = instance->entries[index].value_size;
    ReleaseSRWLockShared(&mutable_instance->lock);
    return RESULT_OK;
}

Result instance_set(PInstance instance, const CHAR *key, const VOID *value, SIZE_T value_size) {
    SIZE_T key_size = 0;
    if (!instance || !valid_key(key, &key_size) || value_size > INSTANCE_MAX_VALUE_SIZE || (value_size && !value)) {
        return RESULT_APP("invalid instance set parameters");
    }

    PBYTE ciphertext = NULL;
    SIZE_T ciphertext_size = 0;
    BYTE iv[AES_BLOCK_SIZE];
    Result result = encrypt_value(value, value_size, &ciphertext, &ciphertext_size, iv);
    if (RESULT_FAILED(result)) return result;

    AcquireSRWLockExclusive(&instance->lock);
    SIZE_T index = find_entry(instance, key);
    if (index == instance->count) {
        result = grow_entries(instance);
        if (RESULT_FAILED(result)) goto cleanup;
        InstanceEntry *entry = &instance->entries[instance->count];
        result = copy_key(key, key_size, &entry->key);
        if (RESULT_FAILED(result)) goto cleanup;
        entry->key_size = key_size;
        index = instance->count++;
    }

    InstanceEntry *entry = &instance->entries[index];
    if (entry->ciphertext) {
        secure_clear(entry->ciphertext, entry->ciphertext_size);
        HeapFree(GetProcessHeap(), 0, entry->ciphertext);
    }
    entry->ciphertext = ciphertext;
    entry->ciphertext_size = ciphertext_size;
    entry->value_size = value_size;
    mem_cpy(entry->iv, iv, sizeof(iv));
    ciphertext = NULL;

cleanup:
    ReleaseSRWLockExclusive(&instance->lock);
    secure_clear(iv, sizeof(iv));
    if (ciphertext) {
        secure_clear(ciphertext, ciphertext_size);
        HeapFree(GetProcessHeap(), 0, ciphertext);
    }
    return result;
}

Result instance_remove(PInstance instance, const CHAR *key) {
    if (!instance || !valid_key(key, NULL)) return RESULT_APP("invalid instance remove parameters");
    AcquireSRWLockExclusive(&instance->lock);
    SIZE_T index = find_entry(instance, key);
    if (index == instance->count) {
        ReleaseSRWLockExclusive(&instance->lock);
        return instance_error(INSTANCE_ERROR_NOT_FOUND, "instance key not found");
    }
    free_entry(&instance->entries[index]);
    if (index + 1 < instance->count) instance->entries[index] = instance->entries[instance->count - 1];
    mem_set(&instance->entries[instance->count - 1], 0, sizeof(InstanceEntry));
    instance->count--;
    ReleaseSRWLockExclusive(&instance->lock);
    return RESULT_OK;
}

BOOL instance_contains(const Instance *instance, const CHAR *key) {
    if (!instance || !valid_key(key, NULL)) return FALSE;
    Instance *mutable_instance = (Instance *)instance;
    AcquireSRWLockShared(&mutable_instance->lock);
    BOOL found = find_entry(instance, key) != instance->count;
    ReleaseSRWLockShared(&mutable_instance->lock);
    return found;
}
