---
title: "Manifests and configuration"
description: "Describe a plugin and declare fields it owns."
sidebar:
  order: 3
---

## Manifest

Every package requires `plugin.toml`:

```toml
[plugin]
name = "Diagnostics"
description = "Record bounded diagnostic events."
```

The manifest is deliberately strict. Unknown root sections and fields are rejected. If `name` is omitted, Veles derives one from the directory, but `description` is required.

## Schema

Return a `ConfigSchema` from `PLUGIN.schema()`:

```python
from buildtools.plugins import Plugin
from buildtools.schema import ConfigField, ConfigSchema, FieldUI, IntDefine


class DiagnosticsPlugin(Plugin):
    def schema(self) -> ConfigSchema:
        return ConfigSchema(
            (
                ConfigField(
                    key="arsenal.diagnostics.event_limit",
                    value_type=int,
                    description="Maximum number of diagnostic events",
                    default=1,
                    minimum=1,
                    maximum=16,
                    cli_flag="diagnostic-event-limit",
                    c_projection=IntDefine("DIAGNOSTIC_EVENT_LIMIT"),
                    ui=FieldUI(label="Diagnostic event limit"),
                ),
            )
        )


PLUGIN = DiagnosticsPlugin()
```

## ConfigField properties

| Property | Purpose |
| --- | --- |
| `key` | Globally unique dotted configuration path |
| `value_type` | `bool`, `int`, `str`, `Path`, tuple, or another validated type |
| `description` | CLI and schema explanation |
| `default` | Makes the field optional; omit it to require the value |
| `choices` | Accepted values and display labels |
| `minimum` / `maximum` | Numeric bounds |
| `validator` | Additional value-level validation |
| `cli_flag` | Optional long CLI flag without `--` |
| `c_projection` | Generate one or more C definitions |
| `secret` | Redact the value from summaries |
| `ui` | Presentation metadata for schema-driven clients |

Core and selected plugin schemas must not collide on keys, CLI flags, or C macro names. `VELES_PLUGIN_` is reserved for generated presence macros.

## Conditional UI and constraints

`FieldUI.visible_when` and `required_when` describe client presentation. Correctness belongs in schema validation, not only in the UI.

Use `ConfigConstraint(kind="any-of", ...)` for conditional alternatives. The service and CLI both evaluate constraints.
