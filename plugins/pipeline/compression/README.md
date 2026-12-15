# Compression pipeline plugin

This pipeline stage compresses the payload before later pipeline stages run. List it before `pipeline.aes` so the artifact is compressed first and then encrypted; at runtime the stage chain decrypts first and decompresses second, because runtime decoding applies the inverse of every stage in reverse selection order.

```toml
[plugins]
pipeline = ["compression", "aes"]

[pipeline.compression]
method = "lz4"
```

## Framing

Both methods wrap the payload in the same container, shared with `src/compression_decode.c`:

```text
[u64 little-endian original size][u64 little-endian body size][codec body]
```

The original-size field lets the runtime decoder allocate and verify its output, while the body-size field makes the frame self-delimiting. Pipeline stages are required to restore the exact byte length they received, so compression rejects truncated bodies and any trailing data. Sizes above 512 MiB are also rejected.

## Methods

| Method | Body |
| --- | --- |
| `lz4` (default) | LZ4 block format, produced by a deterministic, dependency-free greedy encoder built into the plugin. |
| `store` | The payload unchanged; useful for debugging the stage chain or measuring the codec's size impact. |

The runtime decoder is a bounds-checked, byte-wise LZ4 block decoder with no CRT dependencies; overlapping matches are reproduced with forward byte-by-byte copies. A body that violates the format is rejected before any stage sees partial output.

## Notes

- The encoder searches one hash-table candidate per position, which keeps builds fast. Compression ratio depends on the payload; already compressed, encrypted, or high-entropy input can grow by roughly 0.4% because of LZ4 framing overhead.
- The build remains reproducible: encoding involves no randomness and needs no fixed keys, so external encoding works without extra configuration.
- Like every pipeline stage, the codec is a compile-time selection (`COMPRESSION` define); the artifact carries no codec identifier.
