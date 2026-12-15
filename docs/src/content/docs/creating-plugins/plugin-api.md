---
title: "Plugin API reference"
description: "Reference the Python extension and runtime hook contracts."
sidebar:
  order: 5
---

Import public values from `buildtools.plugins` and schema values from `buildtools.schema`.

## Plugin classes

```python
class Plugin:
    def schema(self) -> ConfigSchema: ...
    def configure(self, ctx: ConfigureContext) -> PluginPlan: ...


class ProcessorPlugin(Plugin):
    supported_payload_types: tuple[str, ...]
```

A module must expose `PLUGIN` as a `Plugin` instance. Processor packages must expose a `ProcessorPlugin` with a non-empty subset of `("pe", "shellcode")`.

## Contexts

| Type | Fields |
| --- | --- |
| `ConfigureContext` | `config`, `build_dir` |
| `GenerateContext` | `config`, `outputs`, `tools`, `encode_pipeline`, `verbosity` |
| `TransformContext` | `config`, `build_dir`, `tools`, `verbosity` |

`ResolvedConfig.get()` supports a default and optional runtime type check. `require()` raises when a key is absent. `c_defines()` returns schema-projected definitions.

## Specialized plans

`PipelineStagePlan` contains `name`, `decode_function`, and `prepare`. The callback returns `PreparedPipelineStage(encode, instance_values)`.

`OutputPlan` contains:

- `accepted_core_formats`;
- optional native core customization;
- ordered artifact transforms;
- optional artifact name;
- companion files;
- string summary values.

`ArtifactTransform` declares a name, callback, required tools, and transform conflicts.

## Runtime hooks

```python
Hook(event="after_process", function="record_process_metrics", order=0)
```

Valid events are `after_initialize`, `after_fetch`, `after_decode`, `after_process`, and `after_execute`.

Native signature:

```c
Result record_process_metrics(const HookContext *ctx);
```

`HookContext` contains the instance, borrowed binary and length, entry point, and processor-owned mapped region. Fields become valid only as their stages succeed.

## Validation limits

- Instance keys: ASCII, 1–128 characters, restricted to letters, digits, `.`, `_`, and `-`.
- Instance value: bytes, at most 1 MiB.
- Instance entries: at most 1024 per artifact.
- Generator outputs: inside the build directory and uniquely owned.
- Plugin dependencies and hook function symbols: unique and selected.

Use `plugin validate --config` to exercise these checks with a real plan.
