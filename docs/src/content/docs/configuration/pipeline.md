---
title: "Pipeline stages"
description: "Configure ordered encoders and reverse-order runtime decoders."
sidebar:
  order: 3
---

Pipeline plugins transform payload bytes during artifact preparation and reverse those transformations at runtime.

The bundled pipeline contains `compression` and `aes`. A normal profile compresses first and encrypts second:

```toml
[plugins]
pipeline = ["compression", "aes"]

[pipeline.compression]
method = "lz4"

[pipeline.aes]
keying_method = "none"
```

The order is significant:

```text
input → LZ4 compression → AES-CBC encryption → delivery
runtime fetch → AES-CBC decryption → LZ4 decompression → processor
```

Veles prepares encoders in configuration order and generates the decoder table in reverse order. Compressing before encryption is also more effective than trying to compress encrypted, high-entropy bytes.

## Compression stage

`pipeline.compression.method` accepts:

- `lz4` (default): deterministic LZ4 block compression;
- `store`: framing without compression, useful for debugging stage order.

Both modes include the original and encoded lengths in a bounded runtime frame. The decoder rejects malformed data, trailing bytes, and decoded sizes above 512 MiB.

## AES stage

The AES stage uses a random 16-byte key by default. `keying_method` controls whether that key is stored directly or protected with an expected runtime environment value:

```toml
[pipeline.aes]
keying_method = "hostname"
keying_env_value = "LAB-WORKSTATION"
```

Supported methods are `none`, `domain`, `hostname`, and `username`. For external encoding, set a fixed 32-character hexadecimal key:

```toml
[instance]
aes_key = "00112233445566778899aabbccddeeff"
```

Treat fixed key material as a secret and do not commit production values.

## External encoding

`encode-payload` uses the same selected stage preparation as a normal build:

```bash
python veles.py encode-payload payload.bin \
  --config build.toml \
  --stages compression,aes \
  --output payload.encoded
```

AES external encoding requires `instance.aes_key`; normal builds can generate and pack the key automatically. Use `plugin list` to inspect the stage IDs available in the current installation.
