---
title: "Tutorials"
description: "Follow complete workflows from profile to published output."
sidebar:
  order: 1
---

Tutorials are task-oriented. Each starts with a small profile, changes one concern, and ends with a command you can verify through `plan` before compiling.

## Suggested path

1. [Build a minimal executable](/tutorials/minimal-build/) — learn the relationship between input type, processor, core, and output.
2. [Construct a transformation pipeline](/tutorials/transformation-pipeline/) — add ordered build-time and runtime stages.
3. [Runtime features and output formats](/tutorials/runtime-features/) — add arsenal packages and choose alternate publication formats.

For extension work, continue with [Create your first plugin](/creating-plugins/first-plugin/). For remote automation, see [Run Veles as a service](/integrations/service/).

## How to use the examples

- Use only benign inputs in an authorized test environment.
- Copy each example into a separate TOML profile.
- Replace repository-specific paths before running it.
- Run `doctor` and `plan` first.
- Keep the complete build log with the profile that produced it.

```bash
python veles.py doctor --config tutorial.toml
python veles.py plan --config tutorial.toml
python veles.py build --config tutorial.toml -v
```

Examples intentionally favor explicit settings over defaults so that a reader can see the relationship between sections.
