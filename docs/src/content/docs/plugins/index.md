---
title: "Plugin system overview"
description: "Learn how Veles discovers and assembles plugin packages."
sidebar:
  order: 1
---

A plugin is a directory at `plugins/<category>/<name>/`. Its ID is `<category>.<name>` and it must contain `plugin.toml`.

```text
plugins/
└── arsenal/
    └── command_line/
        ├── plugin.toml
        ├── plugin.py
        ├── README.md
        ├── include/
        └── src/
```

## Bundled plugins

The current checkout includes these packages:

| Category | IDs |
| --- | --- |
| Arsenal | `amsi`, `command_line`, `debugger_detection`, `etw`, `iat_masking`, `sleep`, `unhooking`, `vm_detection` |
| Delivery | `pdf`, `resource`, `url` |
| Pipeline | `aes`, `compression` |
| Processor | `modulestomp`, `pe`, `shellcode` |
| Injection | `thread` |
| Output | `powershell`, `raw` |

Selection values use the short name inside their category, while CLI output and dependency declarations use the full ID. For example, `delivery = "resource"` selects `delivery.resource`.

Run the authoritative inventory for the checkout you are using:

```bash
python veles.py plugin list
```

## Discovery

Veles automatically discovers conventional C files under `src/` and adds `include/` when present. A Python module can contribute dynamic configuration and build behavior through a module-level `PLUGIN` object.

`plugin.py` is mandatory for pipeline, processor, and output plugins. C-only arsenal, delivery, or injection packages can rely on the base `Plugin` implementation when they need no schema or dynamic plan. The bundled `injection.thread` package is a concrete manifest-only example.

## Package responsibilities

`plugin.toml` supplies the display name and description. `plugin.py` can provide:

- configuration fields and cross-field constraints;
- C definitions and instance values;
- native sources, headers, libraries, and link inputs;
- generators and required tools;
- runtime hooks and plugin dependencies;
- pipeline encoder/decoder contracts;
- processor payload compatibility;
- output packaging and transforms.

## Selection isolation

Only selected packages enter the combined schema and build graph. Configuration for an unselected plugin is rejected, and its sources, includes, tools, libraries, and generators do not enter the build.

## Validation

```bash
python veles.py plugin list
python veles.py plugin validate --all
python veles.py plugin validate arsenal.command_line \
  --config deployment/presets/command-line-tool.toml
```

Static package validation checks structure and schema ownership. Validation with a profile also configures and normalizes the plan, verifies selected dependencies, and builds the native source graph.

Continue with the category pages for real configuration examples, or [Creating plugins](/creating-plugins/) for the extension workflow.
