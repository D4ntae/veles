---
title: "Construct a transformation pipeline"
description: "Combine bundled LZ4 compression and AES encryption and verify reverse decoder order."
sidebar:
  order: 3
---

This tutorial uses the bundled `pipeline.compression` and `pipeline.aes` implementations.

## Configure the stages

Add the following to a complete profile such as the one from [Plan a minimal build](/tutorials/minimal-build/):

```toml
[plugins]
pipeline = ["compression", "aes"]

[pipeline.compression]
method = "lz4"

[pipeline.aes]
keying_method = "none"
```

Encoding follows profile order:

```text
input → LZ4 compression → AES-CBC encryption → delivery
```

The generated runtime pipeline reverses it:

```text
fetch → AES-CBC decryption → LZ4 decompression → processor
```

Compression comes first because encrypted bytes are high entropy and generally do not compress effectively.

## Use environment-bound keying

The AES plugin can protect its generated key with an expected domain, hostname, or username:

```toml
[pipeline.aes]
keying_method = "domain"
keying_env_value = "lab.example"
```

The environment value is required whenever `keying_method` is not `none`.

## Inspect the plan

```bash
python veles.py plugin list
python veles.py plan --config pipeline.toml
```

Verify that `pipeline.compression` precedes `pipeline.aes` in the selected plugins and that the runtime decoder order is reversed.

## External encoding

AES external encoding needs a fixed key so the generated artifact can receive the same runtime value:

```toml
[instance]
aes_key = "00112233445566778899aabbccddeeff"
```

Then run:

```bash
python veles.py encode-payload payloads/test.exe \
  --config pipeline.toml \
  --stages compression,aes \
  --output payload.encoded
```

Treat fixed cryptographic material as a secret. The value above is test-only and must not be reused.
