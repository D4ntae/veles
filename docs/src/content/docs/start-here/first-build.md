---
title: "Your first build"
description: "Prepare a profile, inspect its plan, and publish an artifact."
sidebar:
  order: 3
---

A Veles build starts with a TOML profile and an input file. This walkthrough uses the bundled resource delivery, reflective PE processor, thread injection, and raw output plugins.

## Create a profile

```toml title="build.toml"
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

Inspect the plugins available in the current installation:

```bash
python veles.py plugin list
```

This combination produces an EXE core, embeds the selected PE as resource `101`, maps it with `processor.pe`, and invokes the resulting entry point through `injection.thread`. Optional arsenal packages and pipeline stages remain empty for the first build.

`payload.path` is contributed by `delivery.resource`; it is not part of the stable core schema. The resource ID is optional and defaults to `101`. Relative payload paths used by bundled delivery plugins are resolved from the repository root.

## Build

```bash
python veles.py build --config build.toml -v
```

Successful artifacts are published transactionally under `dist/`. Intermediate state stays under `cache/`; a failed build does not replace the previous successful distribution.

Use only benign inputs in an isolated, authorized test environment. Keep the resolved profile and build log with every artifact you retain.
