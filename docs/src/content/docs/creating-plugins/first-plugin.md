---
title: "Create your first plugin"
description: "Scaffold, select, and validate a tutorial-only plugin package."
sidebar:
  order: 2
---

This tutorial creates a C-only arsenal package named `audit_marker` to demonstrate package discovery and validation.

## Scaffold the package

Preview the generated paths:

```bash
python veles.py plugin new arsenal audit_marker \
  --display-name "Audit marker" \
  --dry-run
```

Create them:

```bash
python veles.py plugin new arsenal audit_marker \
  --display-name "Audit marker"
```

The package contains:

```text
plugins/arsenal/audit_marker/
├── plugin.toml
├── include/arsenal/audit_marker.h
└── src/audit_marker.c
```

## Describe the package

```toml title="plugins/arsenal/audit_marker/plugin.toml"
[plugin]
name = "Audit marker"
description = "Provide a tutorial marker for authorized tests."
```

The manifest accepts only `name` and `description`.

## Implement native code

Keep exported declarations in the generated header and implementation in `src/`. Conventional source and include paths are discovered automatically whenever the package is selected.

A C-only package uses the default empty `PluginPlan`. Add `plugin.py` later if it needs schema fields, definitions, instance values, dependencies, generators, or hooks.

## Select it

```toml
[plugins]
arsenal = ["audit_marker"]
pipeline = []
delivery = "resource"
processor = "pe"
injection = "thread"
output = "raw"

[build]
payload_type = "pe"

[payload]
path = "payloads/test.exe"
format = "exe"
```

`audit_marker` exists after scaffolding; every companion ID above is bundled. Use a benign test PE at `payloads/test.exe` for a later build.

## Validate it

Static package validation does not require a complete profile:

```bash
python veles.py plugin validate arsenal.audit_marker
```

After choosing real companion packages:

```bash
python veles.py plugin validate arsenal.audit_marker --config build.toml
python veles.py plan --config build.toml
```

The profile-aware command normalizes the plan and builds the complete native graph.

See [Manifests and configuration](/creating-plugins/manifest/) and [Plugin API reference](/creating-plugins/plugin-api/).
