---
title: "Plan a minimal build"
description: "Use a minimal profile to understand an end-to-end build."
sidebar:
  order: 2
---

This tutorial uses the bundled resource delivery, reflective PE processor, thread injection, and raw output plugins.

## Profile

```toml title="minimal.toml"
[plugins]
arsenal = []
pipeline = []
delivery = "resource"
processor = "pe"
injection = "thread"
output = "raw"

[build]
mode = "debug"
payload_type = "pe"
api_hashing = "none"
syscalls = "normal"
llvm_passes = []
subsystem = "console"
main_thread = "terminate"

[payload]
path = "payloads/test.exe"
format = "exe"

[delivery.resource]
id = 101
```

## Resolve the choices

This profile completes a real bundled chain:

1. `delivery.resource` encodes the payload and embeds it as PE resource `101`.
2. An empty pipeline passes the payload through unchanged.
3. `processor.pe` accepts `pe` and returns a mapped entry point.
4. `injection.thread` creates a thread at that entry point and waits for it.
5. `output.raw` publishes the EXE core directly.

## Inspect the plan

Create `payloads/test.exe` from a benign x64 Windows test program, then run:

```bash
python veles.py plugin list
python veles.py doctor --config minimal.toml
python veles.py plan --config minimal.toml
```

Confirm the plan contains one package for each required category, no pipeline stages, no optional arsenal hooks, and an EXE core accepted by `output.raw`.

## Build

```bash
python veles.py build --config minimal.toml -v
```

Use a benign test input in an isolated, authorized environment.

## Change the input type

For raw shellcode, change all three related choices together:

```toml
[plugins]
processor = "shellcode"
output = "raw"

[build]
payload_type = "shellcode"

[payload]
path = "payloads/test.bin"
format = "shellcode"
```

Veles rejects processor/input and output/core mismatches during plan resolution.
