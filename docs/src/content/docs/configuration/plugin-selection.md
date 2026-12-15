---
title: "Plugin selection and compatibility"
description: "Select one plugin per core stage and validate their contracts."
sidebar:
  order: 4
---

The `[plugins]` table selects packages by category. This example uses bundled implementations only:

```toml
[plugins]
arsenal = ["debugger_detection", "iat_masking"]
pipeline = ["compression", "aes"]
delivery = "resource"
processor = "pe"
injection = "thread"
output = "raw"
```

Use `plugin list` to inspect the IDs available in the current installation.

## Cardinality

| Category | Selection rule | Role |
| --- | --- | --- |
| Arsenal | Zero or more, unordered | Optional runtime capabilities |
| Delivery | Exactly one | Supplies encoded bytes |
| Pipeline | Zero or more, ordered | Encodes at build time and decodes at runtime |
| Processor | Exactly one | Prepares decoded bytes and returns an entry point |
| Injection | Exactly one | Invokes the entry point |
| Output | Exactly one | Packages the compatible core artifact |

## Processor compatibility

Every processor declares its accepted decoded input types. For example, a PE image loader accepts `pe`, while a raw-byte loader accepts `shellcode`. The ID does not establish compatibility; the package metadata does.

```toml
[build]
payload_type = "pe"

[plugins]
processor = "pe"
```

Veles rejects this profile if the selected processor does not declare `pe` support.

## Output compatibility

Every output plan declares accepted core formats. Bundled `output.raw` accepts EXE, DLL, and shellcode cores, while `output.powershell` accepts only shellcode.

## Dependencies

A plugin can declare `requires=("category.name", ...)`. Required packages must also be selected; dependencies are not enabled implicitly. This keeps the final graph visible in the profile.

## Presence definitions

Veles generates a sanitized macro for every discovered plugin ID:

```c
#ifndef VELES_PLUGIN_ARSENAL_COMMAND_LINE
#define VELES_PLUGIN_ARSENAL_COMMAND_LINE 0
#endif

#if VELES_PLUGIN_ARSENAL_COMMAND_LINE
#include "arsenal/command_line.h"
#endif
```

Use these definitions for optional source-level relationships. They do not replace a declared dependency when one package cannot function without another.
