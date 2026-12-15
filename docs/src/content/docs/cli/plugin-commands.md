---
title: "Plugin commands"
description: "List, scaffold, and validate plugin packages."
sidebar:
  order: 5
---

The plugin subcommands operate on packages under `plugins/`.

## List installed packages

```bash
python veles.py plugin list
```

This command is the authoritative source of plugin IDs for the current installation.

## Scaffold a package

```bash
python veles.py plugin new arsenal audit_marker \
  --display-name "Audit marker"
```

Use `--dry-run` to print the files without writing them. The scaffold validates category, name, destination, and category-specific arguments before creating anything.

Category-specific requirements include:

- Output plugins require `--core-output exe|dll|shellcode`.
- Processor plugins require one or more `--payload-type pe|shellcode` flags.
- Pipeline plugins require `--decoder-function`.

Example:

```bash
python veles.py plugin new processor shellcode_loader \
  --display-name "Shellcode loader" \
  --payload-type shellcode \
  --dry-run
```

These commands create local tutorial packages for extension development.

## Validate packages

Validate one local package:

```bash
python veles.py plugin validate arsenal.audit_marker
```

Validate every discovered package:

```bash
python veles.py plugin validate --all
```

Static validation checks manifests, expected module exports, schema ownership, and category-specific interfaces.

## Validate a resolved plan

```bash
python veles.py plugin validate arsenal.audit_marker --config build.toml
```

With `--config`, Veles also normalizes the plan, verifies dependencies, combines conventional and dynamic native inputs, and validates generator and hook contracts. A profile-aware check requires compatible companion package IDs from `plugin list`.
