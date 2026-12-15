---
title: "Integration and deployment"
description: "Run Veles as a service or connect an operator client."
sidebar:
  order: 1
---

The FastAPI deployment turns the CLI build workflow into an authenticated, single-worker job service. Integrations consume its schema, presets, and artifact lifecycle rather than duplicating Veles’s configuration rules.

```text
operator client
    │ login, schema, presets
    │ multipart build request
    ▼
Veles FastAPI service
    │ preflight with `veles.py plan`
    │ queued single build worker
    ▼
isolated job directory → status/log → artifact download
```

## Integration choices

- Use the **CLI** when automation runs on the build host and can manage its own workspace.
- Use the **service API** when multiple clients need a stable authenticated boundary.
- Use an existing **Adaptix or Cobalt Strike adapter** when operating inside those supported clients.
- Build a new adapter against `/api/v1/schema` and the artifact endpoints instead of hard-coding plugin fields.

## Important boundaries

- The service must run with one Uvicorn worker.
- One process owns the build workspace, enforced by `/data/service.lock`.
- All routes except login and browser preflight require a bearer token.
- Every authenticated user currently has equal access and can create users.
- CORS is intentionally permissive; protect the service with trusted network access and HTTPS.
- Inputs, logs, and outputs persist under the configured data directory.

Begin with [Run Veles as a service](/integrations/service/) and then follow [Authentication and API usage](/integrations/authentication-api/).
