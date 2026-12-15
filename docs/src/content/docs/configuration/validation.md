---
title: "Validation and diagnostics"
description: "Understand schema, compatibility, plan, and toolchain failures."
sidebar:
  order: 5
---

Veles validates a profile in layers so errors appear before compilation.

## Bootstrap validation

The first pass reads all plugin selections from `[plugins]`, including the ordered `[plugins].pipeline` array. It verifies table shapes, category cardinality, duplicate stages, and plugin identifiers.

Inspect the plugin IDs available in the current installation before configuring a profile:

```bash
python veles.py plugin list
```

## Combined schema

The core schema is merged with schemas from selected packages. This pass catches:

- unknown keys and tables;
- missing required values;
- wrong types, choices, or numeric ranges;
- duplicate CLI flags or C definitions;
- configuration for packages that were not selected.

## Compatibility

Processors declare accepted decoded input types. Output plugins declare accepted core formats. Veles reports a mismatch before compilation, for example:

```text
selected processor does not support payload type 'shellcode'
```

The diagnostic identifies the selected package and incompatible payload type.

## Cross-field constraints

Fields can declare conditional alternatives through `ConfigConstraint`. A signing workflow, for example, may require either a domain or a certificate file when enabled. UI visibility is descriptive; schema validation remains authoritative.

## Plan validation

`plan` configures selected packages without compiling:

```bash
python veles.py plan --config build.toml
```

It validates dependency selection, plan types, source and include paths, generated definitions, hooks, generator outputs, required tools, provider compatibility, and output compatibility.

## Toolchain diagnostics

```bash
python veles.py doctor --config build.toml
```

`doctor` verifies LLVM 22 and the xwin layout, then adds tools and assets required by the selected profile.

## Diagnostic profile shape

The following profile shows the structure used for diagnostics:

```toml
[plugins]
arsenal = []
pipeline = []
delivery = "resource"
processor = "shellcode"
injection = "thread"
output = "raw"

[build]
mode = "debug"
payload_type = "shellcode"

[payload]
path = "payloads/test.bin"
format = "shellcode"
```

Confirm the selected IDs with `plugin list`, then run `plan` and `doctor` before `build`.
