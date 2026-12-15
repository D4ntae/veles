---
title: "build.toml reference"
description: "Understand the stable profile structure and schema-owned fields."
sidebar:
  order: 2
---

A profile combines stable core tables with fields contributed by selected plugins and providers. Unknown keys are errors.

## Minimal structure

The profile below uses only bundled plugins and is a valid starting point for an EXE build:

```toml
[plugins]
arsenal = []
pipeline = []
delivery = "resource"
processor = "pe"
injection = "thread"
output = "raw"

[build]
mode = "release"
payload_type = "pe"
api_hashing = "none"
syscalls = "normal"
llvm_passes = []
subsystem = "windows"
main_thread = "loop"

[payload]
path = "payloads/test.exe"
format = "exe"

[delivery.resource]
id = 101
```

Use `python veles.py plugin list` to inspect the IDs available in the current installation.

## Stable core fields

| Field | Default | Meaning |
| --- | --- | --- |
| `build.mode` | `release` | `release` or `debug` compilation |
| `build.payload_type` | `pe` | Decoded input type: `pe` or `shellcode` |
| `build.api_hashing` | unset | `all` or `none` |
| `build.syscalls` | unset | `normal`, `direct`, or `indirect` |
| `build.llvm_passes` | `[]` | Ordered pass names |
| `build.subsystem` | `windows` | `windows` (GUI) or `console` for an EXE core |
| `build.main_thread` | `loop` | Loop or terminate after execution returns |
| `payload.format` | detected | `exe`, `dll`, or `shellcode` before packaging |

## Payload format detection

`payload.format` is inferred from the payload filename when its extension is recognized:

- `.exe` selects `exe`;
- `.dll` selects `dll`;
- `.bin` and `.raw` select `shellcode`.

Detection is case-insensitive. For any other extension, or a path without an extension, set `payload.format` explicitly. A conflicting explicit format is rejected for recognized extensions.

```toml
[payload]
path = "payloads/custom.dat"
format = "shellcode"
```

## Format-specific settings

EXE cores use the Windows GUI subsystem by default. Select the console subsystem when the artifact should attach to a console and expose standard console handles normally:

```toml
[build]
subsystem = "console"

[payload]
format = "exe"
```

The `console` value requires an EXE native core. The build CLI equivalent is `--core-subsystem console`.

DLL cores use Veles's default `DllMain` implementation unless you provide a replacement C source file:

```toml
[payload]
format = "dll"

[build.dll]
source = "entries/custom_dll.c"
```

A relative `build.dll.source` path is resolved from the profile's directory. It must implement the DLL entry contract and cannot be combined with an output plugin that supplies its own DLL entry source.

Shellcode cores use the bundled Crystal Palace provider by default:

```toml
[payload]
format = "shellcode"

[build.shellcode]
provider = "crystal-palace"
```

To use an external provider package, set `provider = "custom"` and point `definition` at its `provider.toml`. A relative definition path is resolved from the profile's directory.

## PE signing

Enable signing and provide either a domain for generated certificate metadata:

```toml
[output.raw.signing]
enabled = true
domain = "example.test"
```

or an existing PFX certificate and optional password:

```toml
[output.raw.signing]
enabled = true
pfx = "certificates/signing.pfx"
password = "replace-with-secret"
```

`domain` and `pfx` are alternatives; at least one is required when signing is enabled. The bundled signing implementation belongs to `output.raw`, so its namespace is `output.raw.signing`. Signing is rejected for shellcode cores. Passwords are redacted in configuration summaries.

## Plugin-owned configuration

Selected bundled plugins add namespaced tables such as:

```toml
[delivery.resource]
id = 101

[pipeline.aes]
keying_method = "domain"
keying_env_value = "lab.example"
```

Plugin-owned paths depend on the selected package. Unselected plugin configuration is rejected because its schema is not part of the build.

## Paths

Path resolution depends on the field. `build.dll.source` and `build.shellcode.definition` are resolved from the profile's directory. Current bundled delivery inputs (`payload.path`, `delivery.pdf.template`), `output.powershell.template`, and `output.raw.signing.pfx` are resolved from the repository root. Keep local payloads, credentials, and generated profiles out of version control.
