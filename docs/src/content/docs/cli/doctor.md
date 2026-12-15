---
title: "doctor"
description: "Check base and profile-specific build prerequisites."
sidebar:
  order: 3
---

`doctor` reports missing or incompatible tools before a long build begins.

## Base environment

```bash
python veles.py doctor
```

Without a profile, the command checks the baseline environment used by Veles.

## Profile-aware checks

```bash
python veles.py doctor --config build.toml
```

With `--config`, Veles also resolves the selected plugins and reports their tools and asset requirements. Examples include shellcode-provider tools, signing utilities, archive tooling, or generator-specific dependencies.

The command accepts `--no-color` for CI logs.

## How to use the output

Treat failures in this order:

1. **Python or repository errors:** run from the repository root with Python 3.11+.
2. **Native toolchain errors:** verify LLVM 22, `make`, and the xwin-provided SDK/CRT.
3. **Configuration errors:** run `plan` to locate an invalid field or plugin relationship.
4. **Plugin tool errors:** install or mount the tool named by the selected plugin.
5. **Asset errors:** verify large optional files that may be bind-mounted rather than copied into a container.

A successful `doctor` does not prove that an input payload is valid or that every native source will compile. It proves that Veles can resolve the declared prerequisites for the selected profile.

## CI check

```bash
python veles.py doctor --config build.toml --no-color
python veles.py plan --config build.toml --no-color
```

Run both: `doctor` checks the environment, while `plan` checks the configuration and build graph.
