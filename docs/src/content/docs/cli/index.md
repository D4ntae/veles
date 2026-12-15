---
title: "CLI overview"
description: "Learn the command structure, profiles, and normal CLI workflow."
sidebar:
  order: 1
---

Run the CLI from the repository root:

```bash
python veles.py <command> [options]
```

Running `python veles.py` without a command is equivalent to `python veles.py build`.

## Commands

| Command | Purpose |
| --- | --- |
| `build` | Resolve, compile, transform, and publish an artifact |
| `rebuild` | Clear the cache and run a complete build |
| `plan` | Print the immutable build plan without executing it |
| `doctor` | Check base and profile-specific prerequisites |
| `clean` | Remove cache and distribution directories |
| `compare` | Report bytes that remain identical between two artifacts |
| `encode-payload` | Apply selected pipeline encoders to an external file |
| `add-lsp` | Generate clangd configuration and generated headers |
| `format` | Format or check native source files |
| `plugin` | List, scaffold, and validate plugins |

## Configuration and overrides

Build-oriented commands accept `--config PATH`; the default is `build.toml`. Values resolve in this order:

1. Schema default
2. TOML value
3. CLI override

The build summary prints the source beside each resolved value. Secrets are displayed only as `(set)`.

Plugin flags are dynamic. Veles must read the bootstrap plugin selections before it knows their schemas, so use:

```bash
python veles.py build --config build.toml --help
```

A bare `build --help` shows only core options.

## Shared build options

`build`, `rebuild`, `plan`, and `add-lsp` share options such as:

- `--dist-dir PATH`
- `--cache-dir PATH` (also `--build-dir`)
- `--jobs N`
- `--no-color`
- `-v`

See [build, rebuild, and plan](/cli/build/) for lifecycle details.
