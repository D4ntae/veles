---
title: "Processor plugins"
description: "Prepare decoded bytes and return an executable entry point."
sidebar:
  order: 5
---

The processor receives decoded payload bytes, prepares them for execution, and returns an entry point. Every processor declares the decoded input types it accepts.

## Bundled processors

| Plugin | Accepted `build.payload_type` | Behavior and configuration |
| --- | --- | --- |
| `processor.pe` | `pe` | Reflectively maps a Windows PE. Optional `use_export`; when true, `export_name` is required. |
| `processor.shellcode` | `shellcode` | Copies raw shellcode into executable memory and returns its entry point. No plugin-owned fields. |
| `processor.modulestomp` | `pe` | Maps a PE over a sacrificial DLL. Requires `dll`; supports optional exported entry-point selection. |

A PE-processing profile can select the reflective mapper:

```toml
[plugins]
processor = "pe"

[build]
payload_type = "pe"

[processor.pe]
use_export = true
export_name = "Run"
```

Module stomping has a required Windows DLL path:

```toml
[plugins]
processor = "modulestomp"

[build]
payload_type = "pe"

[processor.modulestomp]
dll = 'C:\Windows\System32\version.dll'
use_export = false
```

For raw shellcode, select `processor.shellcode` and set `build.payload_type = "shellcode"`.

## Processor result

After successful processing, the core and hooks can access:

- the decoded `binary` and `binary_length`;
- the returned `entry_point`;
- processor-owned `mapped_address` and `mapped_length` values, when applicable.

Mapped-memory semantics vary by processor. Consumers must treat the mapped region as borrowed and processor-owned.

## Compatibility

A processor class declares `supported_payload_types`. Veles rejects the profile before compilation when `build.payload_type` is not included. This keeps input interpretation separate from the injection mechanism that eventually receives the entry point.
