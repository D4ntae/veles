---
title: "Run Veles as a service"
description: "Deploy the authenticated single-worker build API."
sidebar:
  order: 2
---

## Local Docker deployment

From the repository root:

```bash
docker compose -f deployment/docker-compose.yaml up --build
```

The API listens on `http://127.0.0.1:8000`. The `veles-data` volume stores SQLite metadata, job directories, artifacts, and rotating service logs.

The image copies `deployment/presets/` into `/app/presets`. A clean checkout ships command-line EXE and PowerShell-output presets, so the **Profile** menu lists them after sign-in. Keep credentials and private profiles outside the build context. Payloads are not bundled: supply a compatible payload when submitting a build.

No mount is needed to use bundled presets. For local development, the optional Compose override mounts the host preset directory **in place of** the bundled collection and also exposes local payloads. Make both directories readable by container UID/GID `10001:10001`:

```bash
mkdir -p deployment/presets payloads
docker compose -f deployment/docker-compose.yaml \
  -f deployment/compose.inputs.example.yaml up --build
```

The optional mounts refuse missing host paths instead of creating them. No mounts for removed plugins or proprietary application assets are included.

## Service settings

| Variable | Default | Purpose |
| --- | --- | --- |
| `VELES_DATA_DIR` | `/data` | Database, jobs, artifacts, lock, and logs |
| `VELES_PRESET_DIR` | `/app/presets` in Docker; `deployment/presets/` locally | Preset TOML directory |
| `VELES_BUILD_WORKSPACE` | repository root | Checkout containing `veles.py` |
| `VELES_BUILD_TIMEOUT` | `900` | Maximum build duration in seconds |
| `VELES_QUEUE_POLL_INTERVAL` | `1` | Worker queue polling interval |
| `VELES_INITIAL_USERNAME` | `veles` | First user when the database is empty |
| `VELES_INITIAL_PASSWORD` | randomly generated | Optional first password; if supplied, must be at least 12 characters and is not printed |
| `VELES_TOKEN_TTL_HOURS` | `12` | Bearer-token lifetime |

Initial credentials are used only when the database contains no users. Find the generated password with `docker compose -f deployment/docker-compose.yaml logs veles-server`. It is printed once to container stdout, not to the rotating service log. Restarting with the same volume preserves the account and does not print another password. If no password appears, check whether you set `VELES_INITIAL_PASSWORD` or are reusing an existing volume before assuming startup failed. After signing in, check for **Online** in the frontend, then change the initial password. Restrict access to Docker logs and any log collectors.

## Container security boundary

The supplied image runs as UID/GID `10001:10001`. Compose drops all Linux capabilities, enables `no-new-privileges`, and makes the root filesystem read-only. Source templates and the SDK remain immutable; each container start copies the source into a disposable `/work` tmpfs. Only `/data` persists. `/work` is limited to 2 GiB and `/tmp` to 1 GiB; both count toward the container's memory use.

Compose defaults to 2 CPUs, 4 GiB RAM and 256 processes. Adjust `VELES_CPU_LIMIT`, `VELES_MEMORY_LIMIT`, and `VELES_PID_LIMIT` for your host. Oversized builds may fail at these limits. Equivalent restrictions must be supplied when using `docker run` directly; they are not properties of the image itself. Keep Docker's default seccomp profile enabled. Containers need not be privileged and must never receive the Docker socket or host workspace mounts.

**This is defense in depth, not a sandbox for hostile inputs.** All users are trusted collaborators. Compiler and plugin code executes inside the same container as the API and can access its data. Do not offer this deployment to untrusted tenants. Use a separate disposable VM/worker security boundary if hostile-input isolation is required.

Existing data volumes created by the old root-running image need an offline ownership migration to `10001:10001` before startup. Back up the volume first; the non-root entrypoint intentionally does not escalate privileges to repair ownership.

## Secrets and retention

Verbose (`-vv`) builds remain enabled. Built-in transform diagnostics and service preflight/build streams redact exact configured secret values, including values spanning stream reads. Bootstrap passwords are removed from build-process environments. This is not a guarantee against malicious plugins deliberately encoding or exfiltrating secrets.

Submitted profiles and attachments are stored in plaintext so jobs can be retried. The service restricts its data directories to the owner, and the container uses a private file-creation mask. Treat the data volume, backups, and host integration credential stores as sensitive; use storage encryption and an appropriate retention policy. External tools may receive secrets in process arguments, so do not share the container's process namespace with untrusted users. Existing logs/backups are not retroactively scrubbed.

## Single ownership

Run Uvicorn with exactly one worker:

```bash
uvicorn deployment.app.main:app \
  --host 0.0.0.0 \
  --port 8000 \
  --workers 1
```

The service obtains an exclusive OS lock at `<data-dir>/service.lock`. A second process using the same data directory refuses to start. Scaling requires redesigning queue and workspace ownership, not simply increasing the worker count.

## Logs and persistence

Lifecycle events go to stdout and `<data-dir>/logs/service.log`. File logs rotate at 10 MiB with five backups. Compiler output remains in each job’s `build.log`.

## Deployment checklist

- Set long, unique initial credentials before first startup.
- Terminate HTTPS at a trusted reverse proxy.
- Restrict network access; permissive CORS is not an authorization boundary.
- Back up or intentionally expire the data volume.
- Rebuild the image when changing bundled presets; manage any mounted overrides separately.
- Preserve the non-root, read-only-root, capability and resource restrictions.
- Protect the data volume and backups as secret-bearing storage.
- Add a health check and restart policy in the target environment.
