---
title: "Output plugins"
description: "Package or transform a compatible core artifact."
sidebar:
  order: 7
---

Output plugins package a core artifact; they do not choose `payload.format` on their own. Each output declares which core formats it accepts.

## `output.raw`

Raw output accepts EXE, DLL, and shellcode cores and publishes the selected core without another wrapper:

```toml
[plugins]
output = "raw"

[payload]
format = "exe"
```

For EXE and DLL cores, it can also sign the PE:

```toml
[output.raw.signing]
enabled = true
domain = "example.test"
```

Alternatively, set `pfx` and optional `password`. Signing requires OpenSSL and `osslsigncode`, and is rejected for shellcode cores.

## `output.powershell`

PowerShell output accepts only a shellcode core and wraps its base64 bytes in a PowerShell launcher:

```toml
[plugins]
output = "powershell"

[payload]
format = "shellcode"

[output.powershell]
template = "templates/custom-wrapper.ps1" # optional
```

If `template` is omitted, the bundled wrapper is used. A useful custom template should contain `{{SHELLCODE_B64}}`; the transform replaces each occurrence of that marker and publishes a `.ps1` file.

## Output contract

An `OutputPlan` declares:

- accepted core formats;
- optional native core customization;
- ordered artifact transforms;
- the published artifact name;
- companion files;
- bounded summary values.

Veles validates the selected `payload.format` against `accepted_core_formats` before compilation. A shellcode provider conversion, when requested, runs before the output wrapper; for example, the bundled PowerShell preset converts the native DLL intermediate with Crystal Palace and then applies the PowerShell transform.
