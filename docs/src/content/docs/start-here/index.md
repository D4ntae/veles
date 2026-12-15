---
title: "What is Veles?"
description: "Understand Veles’s architecture and composable build model."
sidebar:
  order: 1
---

Veles is a configuration-driven build system for producing Windows loader artifacts. A build profile selects a core format and a set of plugins, and Veles turns that selection into a compiled artifact for authorized red-team and penetration-testing scenarios.

This provides fine-grained control over loader behavior without maintaining a separate codebase for every test case. Profiles can capture a specific threat-emulation workflow, endpoint-control validation, or a constrained environment.

## The build model

Veles keeps orchestration separate from implementation:

```text
build.toml
    │
    ├─ core format and build settings
    ├─ one delivery, processor, injection, and output plugin
    ├─ zero or more ordered pipeline stages
    └─ zero or more arsenal plugins
    │
    ▼
validated schema and build plan
    │
    ▼
native artifact → optional transforms → published output
```

Only **selected** plugin packages contribute source files, headers, libraries, generated data, build steps, and runtime hooks. This keeps unrelated implementations out of the resulting build.

## Runtime stages

The shared loader coordinates five stages:

1. `initialize` prepares the loader instance.
2. `fetch` obtains the transformed payload through the selected delivery plugin.
3. `decode` reverses the configured encoding pipeline.
4. `process` maps or prepares the decoded payload.
5. `execute` invokes the selected injection implementation.

Plugins can register callbacks after each successful stage. See [Runtime hooks](/plugins/runtime-hooks/).

## Plugin categories

| Category | Selection | Responsibility |
| --- | --- | --- |
| Arsenal | Multiple | Optional runtime capabilities and hooks |
| Delivery | One | Embeds or retrieves the transformed payload |
| Pipeline | Ordered | Build-time encoders and matching runtime decoders |
| Processor | One | Prepares a decoded PE or shellcode input |
| Injection | One | Executes the processor-provided entry point |
| Output | One | Packages a compatible core artifact |

Core format is independent from final packaging. For example, `payload.format = "shellcode"` requests shellcode production. `output.raw` publishes those bytes directly, while `output.powershell` wraps them in the bundled PowerShell template. Use `plugin list` to inspect the plugin IDs available in the current installation.

## Ways to use Veles

- **CLI:** best for local development, automation, and plugin work.
- **Build service:** a single-worker FastAPI deployment with authenticated job submission and artifact retrieval.
- **Operator integrations:** schema-driven Adaptix and Cobalt Strike clients built on the service API.

Continue with [Installation](/start-here/installation/) or go directly to [Your first build](/start-here/first-build/).
