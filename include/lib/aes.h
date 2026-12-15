#pragma once

#include <windows.h>
#include "lib/result.h"

#define AES128_KEY_SIZE 16
#define AES_BLOCK_SIZE 16

typedef struct {
    BYTE round_key[176];
    BYTE iv[AES_BLOCK_SIZE];
} AES_CTX;

// Initializes an AES-128 context. The key and IV are borrowed for this call.
Result aes_init(AES_CTX *ctx, const BYTE *key, const BYTE *iv);

// Encrypts or decrypts complete CBC blocks in place. The buffer remains owned
// by the caller and len must be a multiple of AES_BLOCK_SIZE.
Result aes_encrypt(AES_CTX *ctx, BYTE *buf, SIZE_T len);
Result aes_decrypt(AES_CTX *ctx, BYTE *buf, SIZE_T len);
