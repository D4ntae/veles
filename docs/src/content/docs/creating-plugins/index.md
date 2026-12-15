---
title: "Creating plugins"
description: "Choose a category and implement a validated extension package."
sidebar:
  order: 1
---

Before writing code, choose the category that owns the behavior:

| Category | Implement when you need to… |
| --- | --- |
| Arsenal | add an optional runtime capability or hook |
| Delivery | change how encoded bytes are supplied |
| Pipeline | add paired build-time encoding and runtime decoding |
| Processor | support a decoded payload mapping strategy |
| Injection | change how a prepared entry point is invoked |
| Output | package or transform a compatible core artifact |

Do not use an arsenal plugin to replace a core stage, or an output plugin to choose the core format. Keeping category contracts narrow is what makes packages composable.

## Development loop

1. Scaffold the package with `plugin new`.
2. Fill in `plugin.toml`.
3. Add schema fields only for values the package owns.
4. Implement native sources and, where required, `plugin.py`.
5. Validate the package.
6. Select it in a small profile and validate the resolved plan.
7. Run `plan`, `add-lsp`, and a representative build.
8. Add user-facing documentation and examples.

```bash
python veles.py plugin validate category.name
python veles.py plugin validate category.name --config build.toml
python veles.py plan --config build.toml
python veles.py add-lsp --config build.toml
```

## Trust boundary

`plugin.py` and provider implementations are trusted build code. They run with the permissions of the Veles process. A manifest is descriptive; it is not a safe sandbox for untrusted executable recipes.

Package assets and generated outputs are path-validated, but you should still review third-party plugin Python and native code before selecting it.

Start with [Create your first plugin](/creating-plugins/first-plugin/).
