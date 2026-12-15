---
title: "Injection plugins"
description: "Understand the stage that invokes a prepared entry point."
sidebar:
  order: 6
---

The injection stage receives the entry point produced by the processor and executes it. A profile selects exactly one implementation.

## Bundled `injection.thread`

The current checkout includes one injection package:

```toml
[plugins]
injection = "thread"
```

`injection.thread` is a C-only, manifest-only plugin with no configuration fields. It creates a new thread at the processor-provided entry point, waits for that thread, closes the thread handle, and then returns to the loader.

Because it waits for the created thread, `after_execute` runs only after that thread exits. Other injection implementations may have different completion semantics; each package must document whether it is synchronous, asynchronous, or non-returning.

## Relationship to processors

Processors own decoded-input interpretation, mapping, and entry-point selection. Injection plugins consume the processor result and should not reinterpret `build.payload_type`.

This separation allows an injection implementation to work with several processors when their result contracts are compatible. `injection.thread` is used by the bundled `pe`, `shellcode`, and `modulestomp` processor examples.

## Main-thread behavior

`build.main_thread` controls what the loader thread does after `execute()` and `after_execute` return:

```toml
[build]
main_thread = "loop"
# main_thread = "terminate"
```

Use `plan` to inspect the selected package, native sources, definitions, and hooks.
