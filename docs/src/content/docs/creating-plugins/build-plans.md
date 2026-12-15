---
title: "Implementation and build plans"
description: "Contribute native inputs, generated files, and category-specific behavior."
sidebar:
  order: 4
---

`configure()` receives a resolved configuration and isolated build directory:

```python
from buildtools.plugins import ConfigureContext, Plugin, PluginPlan


class DiagnosticsPlugin(Plugin):
    def configure(self, ctx: ConfigureContext) -> PluginPlan:
        enabled = ctx.config.get("arsenal.diagnostics.enabled", bool, False)
        return PluginPlan(defines=() if not enabled else (...,))
```

It must return the plan type required by its category.

## PluginPlan contributions

| Field | Contribution |
| --- | --- |
| `sources` | Additional native source paths |
| `include_dirs` | Additional compiler include directories |
| `libraries` | Native libraries |
| `defines` | `CDefine` values |
| `instance_values` | Callback returning runtime byte values |
| `generators` | Build-time generator callbacks |
| `link_inputs` | Existing or generator-produced link inputs |
| `requires` | Selected plugin IDs that must also be present |
| `hooks` | Runtime lifecycle callbacks |

Conventional package sources and includes are merged into the dynamic plan automatically.

## Generators

A `GeneratorPlan` declares its outputs and tools before it runs:

```python
GeneratorPlan(
    name="make_table",
    outputs=(ctx.build_dir / "generated" / "table.obj",),
    required_tools=("llvm-rc",),
    run=generate_table,
)
```

Every output must be under the isolated build directory. Generator names and outputs must be unique, and all declared outputs must exist after the callback returns.

`GenerateContext` provides resolved config, declared outputs, resolved tools, the prepared pipeline encoder, and verbosity.

## Category plans

- Pipeline plugins return `PipelinePluginPlan` with `PipelineStagePlan`.
- Output plugins return `OutputPluginPlan` with `OutputPlan`.
- Processor plugins inherit `ProcessorPlugin` and declare `supported_payload_types`.
- Other categories return `PluginPlan`.

Veles validates plan types, paths, definitions, dependencies, hook symbols, and output contracts before executing the build.
