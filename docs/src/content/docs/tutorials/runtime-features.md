---
title: "Runtime features and output formats"
description: "Combine bundled arsenal hooks, core formats, providers, and output plugins."
sidebar:
  order: 4
---

This tutorial uses the bundled plugins and presets to show how the major extension points relate.

## Add optional runtime packages

For a PE payload, add debugger detection, IAT masking, and a configured command line:

```toml
[plugins]
arsenal = ["command_line", "debugger_detection", "iat_masking"]

[arsenal.command_line]
value = 'whoami.exe /all'

[arsenal.debugger_detection]
mode = "flags"

[arsenal.iat_masking]
enabled = true
count = 5
```

`arsenal.command_line` requires `build.payload_type = "pe"`. Use `plan` to inspect hook order and catch that compatibility requirement before compiling:

```bash
python veles.py plan --config profile.toml
```

The complete checked-in example is `deployment/presets/command-line-tool.toml`.

## Produce shellcode

Payload format and final output packaging are separate decisions. The bundled Crystal Palace provider converts the native DLL intermediate when shellcode is requested:

```toml
[payload]
path = "payloads/test.bin"
format = "shellcode"

[build]
payload_type = "shellcode"

[build.shellcode]
provider = "crystal-palace"

[plugins]
processor = "shellcode"
output = "raw"
```

`output.raw` publishes the resulting `veles.bin` directly.

## Wrap shellcode as PowerShell

Change only the output selection to apply the bundled wrapper after provider conversion:

```toml
[plugins]
output = "powershell"

[output.powershell]
# template = "templates/custom-wrapper.ps1" # optional
```

`output.powershell` accepts only `payload.format = "shellcode"`. The complete checked-in example is `deployment/presets/powershell-amsi.toml`.

## Diagnose a combination

```bash
python veles.py plan --config profile.toml --no-color
python veles.py doctor --config profile.toml --no-color
```

An output/core error is a packaging mismatch. A processor/payload error concerns decoded input. Treat the two axes independently.
