---
title: "Runtime hooks"
description: "Attach callbacks to the shared loader lifecycle."
sidebar:
  order: 8
---

A plugin can register callbacks in its `PluginPlan`:

```python
from buildtools.plugins import Hook, PluginPlan

return PluginPlan(
    hooks=(
        Hook("after_initialize", "check_environment"),
        Hook("after_process", "record_process_metrics", order=10),
    )
)
```

These function names demonstrate the hook contract. Each function must be implemented by selected native sources:

```c
Result record_process_metrics(const HookContext *ctx);
```

## Events

Callbacks run after successful core stages:

1. `after_initialize`
2. `after_fetch`
3. `after_decode`
4. `after_process`
5. `after_execute`

Callbacks at one event are sorted by `order`, then plugin ID. A failure stops remaining callbacks at that event.

## HookContext fields

| Stage | Available data |
| --- | --- |
| All | `ctx->instance` |
| After fetch | fetched `binary` and length |
| After decode | decoded `binary` and length |
| After process | decoded binary, entry point, mapped address, mapped length |
| After execute | instance, entry point, mapped address, mapped length; `binary` is cleared |

Buffers are borrowed and valid only for the callback. Decoded and fetched buffers are cleaned up immediately after the after-process hooks, before execution. The mapped region and entry point remain in the context for after-execute hooks and are owned by the processor.

Before execution, a hook failure stops the run and performs the appropriate buffer cleanup. After execution, failure is logged without destroying the instance because launched work may still be active.

## Shared runtime values

Plugins can contribute bounded byte values to the generated instance and read them with `instance_get_exact()`. Keys must be ASCII, at most 128 characters, and unique across selected packages. A single value is limited to 1 MiB and an artifact to 1024 values.

## Optional relationships

When one plugin needs an optional call at a precise source location, use the generated `VELES_PLUGIN_<CATEGORY>_<NAME>` presence macro. Provide a local `0` fallback if the optional package can be absent, and guard both the include and call.
