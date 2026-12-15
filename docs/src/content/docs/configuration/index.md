---
title: "Configuration overview"
description: "Understand how TOML becomes a validated build plan."
sidebar:
  order: 1
---

A Veles profile has two jobs: select plugin packages and provide values for the combined schema owned by the core and those plugins.

## Two-pass resolution

Veles first reads the bootstrap selections:

- `[plugins].arsenal`
- `[plugins].delivery`
- `[plugins].processor`
- `[plugins].injection`
- `[plugins].output`
- `[plugins].pipeline`

It then loads only those packages, combines their schemas with the core schema, and validates the complete profile. Unknown keys and unknown tables are rejected, often with a close-match suggestion.

## Value precedence

For every schema field:

```text
schema default < TOML value < CLI override
```

The resolved build summary records the source of each value. Required fields have no default and must be supplied by TOML or a CLI flag.

## Paths

Paths in a profile are interpreted by the component that owns them. `build.dll.source` and custom provider definitions are resolved relative to the configuration file. Current bundled delivery inputs, PowerShell templates, and signing certificates are resolved relative to the repository root. See the [path table](/configuration/build-toml/#paths) before moving a profile between directories.

The build service materializes uploaded files into an isolated job directory and rewrites the corresponding path fields before preflight.

## Strict validation

Veles validates:

- primitive types, choices, numeric ranges, and custom validators;
- required fields and conditional `any-of` constraints;
- processor and payload-type compatibility;
- output and core-format compatibility;
- plugin dependencies, generator outputs, hooks, C definitions, and instance keys;
- provider manifests and declared assets.

Use `plan` as the authoritative configuration check:

```bash
python veles.py plan --config build.toml
```

See [Anatomy of build.toml](/configuration/build-toml/) for the core fields and [Selecting plugins](/configuration/plugin-selection/) for category rules.
