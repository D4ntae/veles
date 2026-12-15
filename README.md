<div align="center">
  <img src="assets/veles.svg" alt="Veles — Payload Generation Framework" width="760">

  <p><strong>A configuration-driven framework for building composable Windows loader artifacts.</strong></p>
</div>

---

## 0. Navigation

1. [What is Veles?](#1-what-is-veles)
2. [Quick start with Docker](#2-quick-start-with-docker)
3. [Quick start locally](#3-quick-start-locally)
4. [Build a ready artifact](#4-build-a-ready-artifact)
5. [Plugins](#5-plugins)
6. [Useful commands](#6-useful-commands)
7. [Documentation](#7-documentation)
8. [License](#8-license)
9. [Disclaimer](#9-disclaimer)

## 1. What is Veles?

Veles takes an input payload, a TOML build profile, and a set of plugins, then produces a Windows artifact.

Instead of maintaining a separate loader for every engagement, you select the behavior you need:

```text
payload → delivery → decoding pipeline → processor → injection → output
                         + optional runtime features
```

The selected plugins contribute only their own configuration, native sources, hooks, tools, and packaging steps. This makes profiles easy to inspect, reproduce, and adapt to different test cases.

## 2. Quick start with Docker

Docker starts the API and web interface. The supplied setup binds both services to loopback and is for local use by trusted users only. It is not a sandbox for untrusted inputs; do not expose it to the internet.

### 2.1 Start the build service

```bash
docker compose -f deployment/docker-compose.yaml up --build
```

On the first start with a fresh data volume and default settings, the service prints `Initial password for veles:` followed by a random password. Use that password to sign in and restrict access to the logs. If you missed it, use `docker compose -f deployment/docker-compose.yaml logs veles-server`. An existing volume keeps its account and password; restarting does not generate a new one.

### 2.2 Start the frontend

In another terminal:

```bash
docker compose -f deployment/frontend/compose.yaml up --build
```

Open [http://localhost:1234](http://localhost:1234) and sign in as `veles`. You should see the configuration screen and an **Online** indicator once the API is ready. This verifies the setup without submitting a job. Change the initial password after signing in.

The **Profile** menu lists the presets bundled in `deployment/presets/`, including command-line EXE and PowerShell-output examples. Payloads are not bundled: supply a compatible payload when submitting a build. Build metadata and artifacts persist in the `veles-data` Docker volume. See [service deployment](docs/src/content/docs/integrations/service.md) for troubleshooting and volume management.

## 3. Quick start locally

The local CLI is best for plugin development, automation, and direct control over build profiles.

### 3.1 Requirements

- Python 3.11+
- LLVM 22 (`clang-cl`, `clang`, `lld-link`, `llvm-ml`, `llvm-rc`, and `opt`)
- Windows SDK and CRT installed with [`xwin`](https://github.com/Jake-Shadle/xwin)
- `make`
- OpenSSL and `osslsigncode` when PE signing is enabled

See the [installation guide](docs/src/content/docs/start-here/installation.md) for Debian, Ubuntu, and Arch Linux commands.

### 3.2 Set up the CLI

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt

cp build.example.toml build.toml
python veles.py doctor --config build.toml
python veles.py plan --config build.toml
```

`doctor` checks the toolchain. `plan` validates the profile and prints the resolved build graph without compiling anything.

## 4. Build a ready artifact

`build.example.toml` selects PowerShell output and produces a `.ps1` script, not a standalone `.exe`.

```bash
mkdir -p payloads
cp /path/to/your/payload.bin payloads/payload.bin

# Review build.toml, then build.
python veles.py build --config build.toml -v
```

A successful build is published to:

```text
dist/veles.ps1
```

## 5. Plugins

Plugins are packages under `plugins/<category>/<name>/`. A profile selects one plugin for each core stage, any number of arsenal plugins, and an ordered pipeline.

| Type | Selection | Purpose | Bundled examples |
| --- | --- | --- | --- |
| **Delivery** | One | Makes transformed payload bytes available at runtime | PE resource, URL, PDF |
| **Pipeline** | Ordered, optional | Encodes at build time and decodes at runtime | LZ4 compression, AES |
| **Processor** | One | Prepares decoded bytes for execution | Shellcode, reflective PE, module stomping |
| **Injection** | One | Invokes the prepared entry point | New thread |
| **Arsenal** | Any number | Adds runtime behavior and hooks | AMSI/ETW handling, sleep strategies, IAT masking, debugger or VM checks |
| **Output** | One | Packages the compiled core | Raw EXE/DLL/shellcode, PowerShell |

List the plugins in your checkout:

```bash
python veles.py plugin list
python veles.py plugin validate --all
```

A plugin can add configuration fields, C sources, libraries, generators, runtime hooks, required tools, and output transforms. Only selected plugins enter the final build.

### 5.1 Example combinations

- Embed AES-transformed shellcode in an EXE and execute it in a new thread.
- Fetch transformed payload bytes from a URL instead of embedding them.
- Map a PE payload and present it with a configured command line.
- Produce shellcode and wrap it as PowerShell output.
- Build separate profiles for threat replication, endpoint-control validation, or constrained environments.

To create a package skeleton:

```bash
python veles.py plugin new arsenal audit_marker
python veles.py plugin validate arsenal.audit_marker
```

See the [plugin overview](docs/src/content/docs/plugins/index.md) and [plugin creation guide](docs/src/content/docs/creating-plugins/index.md) for the package layout and API.

## 6. Useful commands

```bash
python veles.py plugin list                 # Show available plugins
python veles.py doctor --config build.toml  # Check required tools and assets
python veles.py plan --config build.toml    # Inspect the resolved build plan
python veles.py build --config build.toml   # Build and publish to dist/
python veles.py rebuild --config build.toml # Clean intermediate state and rebuild
python veles.py compare old.exe new.exe     # Report bytes stable at matching offsets
python veles.py clean                       # Remove generated build output
```

## 7. Documentation

- [Architecture and build model](docs/src/content/docs/start-here/index.md)
- [Installation](docs/src/content/docs/start-here/installation.md)
- [Configuration](docs/src/content/docs/configuration/index.md)
- [CLI reference](docs/src/content/docs/cli/index.md)
- [Plugin system](docs/src/content/docs/plugins/index.md)
- [Service deployment](docs/src/content/docs/integrations/service.md)

## 8. License

Veles is available under the [BSD 3-Clause License](LICENSE). See
[Third-party notices](THIRD_PARTY_NOTICES.md) for separately licensed material
bundled with the repository. The shared objects in `llvm-passes/` are built from
the corresponding Veles source in `passes-src/`.

## 9. Disclaimer

The authors of this project are not responsible for any misuse of this software. Veles is provided to help authorized red teamers emulate adversary behavior, quickly adapt to different environments and implement a shared language for tradecraft development.

If EDR or antivirus products detect Veles-generated artifacts through signatures or behavioral patterns, the project will not be updated solely to bypass those detections. All the provided plugins are meant as examples and simple demonstrations, not production ready evasion components. Please do not request changes intended only to counter a specific security product, signature, or detection method.
