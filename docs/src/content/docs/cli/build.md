---
title: "build, rebuild, and plan"
description: "Resolve and execute build plans safely."
sidebar:
  order: 2
---

These commands share the same configuration resolver but stop at different points.

## `plan`

```bash
python veles.py plan --config build.toml
```

`plan` validates configuration and prints the resolved providers, packaging, plugins, hooks, tools, generators, sources, transforms, and native outputs. It does not run generators or compile code.

Run it after changing plugin selections, payload type, core format, providers, or output packaging.

## `build`

```bash
python veles.py build --config build.toml -v
```

A build:

1. Loads bootstrap plugin selections.
2. Combines the core and selected plugin schemas.
3. Applies defaults, TOML values, and CLI overrides.
4. Validates constraints and plugin relationships.
5. Prepares pipeline values and generators.
6. Compiles the selected core and plugin sources.
7. Applies core and output transforms.
8. Publishes the completed files to `dist/`.

Useful options:

| Option | Meaning |
| --- | --- |
| `--clean` | Clear the cache before building |
| `--jobs N` | Set parallel native build jobs |
| `--cache-dir PATH` | Select isolated intermediate state |
| `--dist-dir PATH` | Select the publication directory |
| `-v` | Increase build output detail |
| `--no-color` | Produce plain logs for automation |

## `rebuild`

```bash
python veles.py rebuild --config build.toml
```

`rebuild` is the clean-build form of `build`. It removes cache state first but does not destroy the existing distribution up front. The old output remains available if the replacement fails.

## Core CLI overrides

Examples:

```bash
python veles.py build --config build.toml \
  --build-mode release \
  --core-format exe \
  --core-subsystem console \
  --main-thread terminate
```

Core overrides include build mode, payload type, API hashing, syscall mode, LLVM passes, core format, EXE subsystem, and main-thread behavior. Output transforms such as PE signing are configured in the selected output plugin's TOML namespace rather than as global CLI flags.
