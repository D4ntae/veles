---
title: "Installation"
description: "Install Veles and verify the required toolchain."
sidebar:
  order: 2
---

Veles requires Python for orchestration and a Windows-targeting native toolchain for builds. Docker is the quickest way to obtain the complete environment or you can install all the dependencies locally.

## Docker setup

Start the backend and frontend from the repository root in separate terminals:

```bash
docker compose -f deployment/docker-compose.yaml up --build
docker compose -f deployment/frontend/compose.yaml up --build
```

Open `http://localhost:1234` and sign in as `veles` using the initial password printed in the backend logs on a fresh install. An **Online** indicator after signing in confirms the API is ready; there is no need to submit a job. The **Profile** menu includes the bundled command-line-tool and PowerShell examples. Payloads are not bundled, so every submitted build still needs a compatible payload.

The supplied setup is for trusted users on the local machine. The authenticated API listens on `http://127.0.0.1:8000`. Backend job inputs, metadata, logs, and artifacts are stored in the `veles-data` volume; the compiler workspace is disposable. See [service deployment](/integrations/service/) for bootstrap troubleshooting, optional input mounts, and container restrictions.

## Local CLI setup

A complete base installation needs Python 3.11 or newer, LLVM 22, the Windows SDK and CRT from `xwin`, and `make`. PE signing additionally needs OpenSSL and `osslsigncode`. Shellcode providers and plugins can declare more tools; `doctor` reports requirements from the active profile.

### Debian and Ubuntu

Install the system packages and LLVM 22 from the official LLVM package repository:

```bash
sudo apt update
sudo apt install -y \
  build-essential ca-certificates curl gnupg lsb-release \
  python3 python3-pip python3-venv

# Optional: needed when output.raw PE signing is enabled.
sudo apt install -y openssl osslsigncode

curl -fsSLO https://apt.llvm.org/llvm.sh
chmod +x llvm.sh
sudo ./llvm.sh 22 all
rm llvm.sh
```

The LLVM installer supplies `clang-cl`, `clang`, `lld-link`, `llvm-ml`, `llvm-rc`, and `opt`. Veles accepts their `-22` command names when the distribution does not create unversioned links.

Install Rust and use it to install the Windows SDK and CRT:

```bash
curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs \
  | sh -s -- -y --profile minimal
source "$HOME/.cargo/env"

cargo install xwin --locked
xwin --accept-license --temp splat \
  --output "$HOME/.xwin-cache/splat"
```

### Arch Linux

Install the base packages, plus signing tools if you plan to sign PE output:

```bash
sudo pacman -Syu --needed \
  base-devel ca-certificates curl python python-pip rustup

# Optional: needed when output.raw PE signing is enabled.
sudo pacman -S --needed openssl osslsigncode

rustup default stable
cargo install xwin --locked
xwin --accept-license --temp splat \
  --output "$HOME/.xwin-cache/splat"
```

Arch's unversioned LLVM packages track the latest release, which may not be LLVM 22. Install the official LLVM 22 bundle at a versioned path so system updates do not silently change Veles's compiler:

```bash
LLVM_VERSION=22.1.0
LLVM_DIR="$HOME/.local/opt/llvm-22"

mkdir -p "$LLVM_DIR"
curl -fL \
  "https://github.com/llvm/llvm-project/releases/download/llvmorg-${LLVM_VERSION}/LLVM-${LLVM_VERSION}-Linux-X64.tar.xz" \
  -o "/tmp/llvm-${LLVM_VERSION}.tar.xz"
tar -xJf "/tmp/llvm-${LLVM_VERSION}.tar.xz" \
  --strip-components=1 -C "$LLVM_DIR"
rm "/tmp/llvm-${LLVM_VERSION}.tar.xz"

export PATH="$LLVM_DIR/bin:$HOME/.cargo/bin:$PATH"
printf '%s\n' \
  'export PATH="$HOME/.local/opt/llvm-22/bin:$HOME/.cargo/bin:$PATH"' \
  >> "$HOME/.profile"
```

### Python environment

Create a virtual environment from the repository root on either distribution:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt

cp build.example.toml build.toml
python veles.py doctor --config build.toml
```

### Plugin and provider tools

Plugins and providers can require tools beyond the base installation. Each package should document its dependencies, and `doctor` reports the requirements of the selected profile.

```bash
python veles.py doctor --config build.toml
```

`doctor` combines base checks with requirements declared by the selected profile. Install only the reported dependencies, then run it again before building.

## Repository directories

| Path | Purpose |
| --- | --- |
| `asm/` | Shared assembly sources, including syscall and stack-probing support. |
| `buildtools/` | Python build orchestration, CLI commands, schema handling, plugin discovery, providers, code generation, and toolchain integration. |
| `deployment/` | FastAPI service, React operator interface, Dockerfiles, Compose definitions, and deployment configuration. |
| `docs/` | Astro documentation source, site configuration, link-checking scripts, and generated documentation output. |
| `include/` | Public C headers for the shared loader core and native support libraries. |
| `integrations/` | Operator integrations and adapters, including Adaptix and Cobalt Strike clients. |
| `llvm-passes/` | Compiled LLVM pass modules loaded by pass-enabled builds. |
| `passes-src/` | C++ source and build scripts for the LLVM obfuscation passes. |
| `payloads/` | Optional local directory you can create for payload inputs; it is not included in a clean checkout. |
| `plugins/` | Plugin packages grouped by arsenal, delivery, pipeline, processor, injection, and output category. |
| `providers/` | Shellcode provider packages, metadata, implementation code, and provider assets. |
| `src/` | Shared loader core, core-format entry points, and native support-library implementations. |
| `tools/` | Standalone development and artifact utilities used outside the main build orchestration. |
| `cache/` | Generated sources, object files, provider intermediates, and other disposable build state. |
| `dist/` | Successfully published build artifacts. |

Build output under `cache/` and `dist/` is disposable. `rebuild` clears the build cache but preserves the previous distribution until a replacement build succeeds.

## Verify the checkout

```bash
python veles.py --help
python veles.py plugin validate --all
python veles.py doctor --config build.toml
python veles.py plan --config build.toml
```

A successful `plan` proves that the configuration, plugin graph, provider metadata, and required files can be resolved without compiling the artifact.
