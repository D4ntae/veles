---
title: "Utility and development commands"
description: "Encode payloads, clean state, generate editor files, and format sources."
sidebar:
  order: 4
---

## Encode an external payload

```bash
python veles.py encode-payload input.bin \
  --config build.toml \
  --output encoded.bin
```

The command applies pipeline encoders in configuration order. Override the stage list with `--stages`, and add `--verbose` for details.

External encoding requires reproducible stage preparation. A stage that normally generates random per-artifact values may require a documented fixed configuration value.

## Clean generated state

```bash
python veles.py clean
```

This removes the default `cache/` and `dist/` directories without resolving a profile. Override either path when automation uses isolated workspaces:

```bash
python veles.py clean --cache-dir .work/cache --dist-dir .work/dist
```

## Compare two build artifacts

```bash
python veles.py compare dist/first.exe dist/second.exe
```

`compare` checks bytes at matching file offsets, reports the unchanged and changed
counts, and lists contiguous stable ranges with hexadecimal previews. Stable
ranges must be at least five bytes long. Matching null bytes are ignored by
default so padding does not dominate the result.

For PE artifacts ending in `.exe` or `.dll`, each range is labeled with its PE
section, such as `.text` or `.rdata`. Non-PE artifacts are compared without
section labels.

Useful options:

```bash
python veles.py compare first.exe second.exe --min-run 16
python veles.py compare first.exe second.exe --include-null
python veles.py compare first.exe second.exe --no-color
```

`--min-run` cannot be lower than five. If the artifacts have different sizes,
the report compares their shared length and separately identifies bytes outside
that overlap.

## Generate clangd configuration

```bash
python veles.py add-lsp --config build.toml
```

`add-lsp` resolves the selected build and writes the generated headers and compiler configuration needed by clangd without compiling the final artifact. Re-run it after changing plugin selections or generated definitions.

## Format native sources

Apply formatting:

```bash
python veles.py format
```

Check without modifying files:

```bash
python veles.py format --check
```

The formatter targets tracked C and header files and requires `clang-format`.
