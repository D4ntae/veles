---
title: "Arsenal plugins"
description: "Understand optional runtime capabilities and lifecycle hooks."
sidebar:
  order: 2
---

Arsenal is the unordered multi-select plugin category. It provides optional runtime capabilities that complement the core fetch, decode, process, and execute stages.

```toml
[plugins]
arsenal = ["debugger_detection", "iat_masking", "unhooking"]

[arsenal.debugger_detection]
mode = "flags"

[arsenal.iat_masking]
enabled = true
count = 5

[arsenal.unhooking]
mode = "known_dlls"
```

## Bundled packages

| Plugin | Configuration | Hook behavior |
| --- | --- | --- |
| `arsenal.amsi` | `mode`: `patch`, `patchless`, or `none` | `after_initialize`, order `20` |
| `arsenal.command_line` | required `value` string; PE payloads only | `after_process` order `-100`, restore at `after_execute` order `100` |
| `arsenal.debugger_detection` | `mode`: `flags` or `none` | `after_initialize`, order `-20` when enabled |
| `arsenal.etw` | `mode`: `patch`, `patchless`, or `none` | `after_initialize`, order `10` |
| `arsenal.iat_masking` | `enabled` boolean, `count` from `1` to `16` | `after_initialize` when enabled |
| `arsenal.sleep` | `mode`: `math`, `apihammer`, or `none`; non-negative `sleep_amount` | every lifecycle hook |
| `arsenal.unhooking` | `mode`: `known_dlls`, `disk`, or `none`; optional disk `path` | `after_initialize`, order `-100` when enabled |
| `arsenal.vm_detection` | `[arsenal.vmdetection].mode`: `specs`, `mouse`, or `none` | `after_initialize`, order `-10` when enabled |

The `vm_detection` package currently retains the configuration namespace `arsenal.vmdetection`; use the schema and field name shown above rather than deriving it from the plugin ID.

## Command-line example

The bundled command-line preset combines a real arsenal hook with PE processing:

```toml
[plugins]
arsenal = ["command_line"]
delivery = "resource"
processor = "pe"
injection = "thread"
output = "raw"

[build]
payload_type = "pe"
subsystem = "console"

[arsenal.command_line]
value = 'whoami.exe /all'
```

`value` includes the synthetic `argv[0]`. This plugin rejects shellcode payloads.

## Lifecycle placement

Arsenal behavior usually attaches through [runtime hooks](/plugins/runtime-hooks/). Callbacks at one event are sorted by numeric `order`, then plugin ID. A failing callback prevents later callbacks at that event from running.

Begin with an empty arsenal and add one package at a time. Use `plan` to inspect hook ordering, dependencies, libraries, and generated definitions before compiling:

```bash
python veles.py plan --config build.toml
```
