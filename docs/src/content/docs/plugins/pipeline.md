---
title: "Pipeline plugins"
description: "Transform bytes at build time and reverse them at runtime."
sidebar:
  order: 4
---

A pipeline plugin supplies two linked operations:

- a Python encoder used while preparing the artifact; and
- a C decoder function called by the runtime loader.

The bundled stages are `compression` and `aes`. Select compression first so the build compresses plaintext before encryption:

```toml
[plugins]
pipeline = ["compression", "aes"]

[pipeline.compression]
method = "lz4"

[pipeline.aes]
keying_method = "none"
```

Build-time encoding follows the list from left to right. Veles generates the runtime decoder table in reverse:

```text
input → LZ4 compression → AES-CBC encryption → delivery
fetch → AES-CBC decryption → LZ4 decompression → processor
```

## Bundled stage behavior

| Stage | Build-time behavior | Runtime values and decoder |
| --- | --- | --- |
| `pipeline.compression` | Deterministic `lz4` block encoding or `store` framing | No secret values; `decode_compression`; 512 MiB decoded-size limit |
| `pipeline.aes` | AES-CBC with a random IV and a random or configured 16-byte key | Packs `pipeline.aes.key`; `decode_aes`; optional domain, hostname, or username key protection |

A fixed AES key uses the root-level instance namespace:

```toml
[instance]
aes_key = "00112233445566778899aabbccddeeff"
```

This is required by `encode-payload` when AES is selected. Normal builds may leave it unset and pack a generated key.

## Stage plan

A pipeline plugin returns `PipelinePluginPlan` containing a `PipelineStagePlan`:

```python
PipelineStagePlan(
    name="compression",
    decode_function="decode_compression",
    prepare=prepare_stage,
)
```

The preparation callback returns the encoder and artifact-specific runtime values:

```python
PreparedPipelineStage(
    encode=encode_bytes,
    instance_values={"pipeline.example.key": key_bytes},
)
```

Prepared values are packed into the runtime instance. Pipeline plugins must contribute them through the prepared stage rather than through the base `PluginPlan.instance_values` callback.

## External encoding

```bash
python veles.py encode-payload input.bin \
  --config build.toml \
  --stages compression,aes \
  --output encoded.bin
```

Use `plugin list` to inspect installed stage IDs. See [Pipeline configuration](/configuration/pipeline/) for the bundled field reference and ordering rules.
