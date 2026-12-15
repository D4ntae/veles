---
title: "Authentication and API usage"
description: "Authenticate, submit a build, monitor it, and download outputs."
sidebar:
  order: 3
---

All API routes except login and CORS preflight require a bearer token.

## Log in

```bash
curl -sS http://127.0.0.1:8000/api/v1/auth/login \
  -H 'Content-Type: application/json' \
  -d '{"username":"veles","password":"replace-with-your-password"}'
```

The response includes `access_token`, `expires_at`, and the user. Send the token in every later request:

```bash
-H "Authorization: Bearer $VELES_TOKEN"
```

`POST /api/v1/auth/logout` revokes the current token. Changing a password revokes all active tokens for that user.

## Discover configuration

```bash
curl -sS http://127.0.0.1:8000/api/v1/schema \
  -H "Authorization: Bearer $VELES_TOKEN"

curl -sS http://127.0.0.1:8000/api/v1/presets \
  -H "Authorization: Bearer $VELES_TOKEN"
```

Schema-driven clients should render fields, defaults, visibility, constraints, plugin choices, and upload metadata from this response.

## Submit a profile and payload

Supply exactly one of `profile`, `preset`, or JSON `configuration`:

```bash
curl -sS http://127.0.0.1:8000/api/v1/artifacts \
  -H "Authorization: Bearer $VELES_TOKEN" \
  -F profile=@build.toml \
  -F payload=@payload.bin
```

The service saves inputs in an isolated UUID job directory and runs `veles.py plan` as a preflight. Invalid profiles return `422` with bounded plan output. Accepted jobs return `202` and URLs for status, logs, and eventual download.

Generated JSON configurations can attach files using parallel `attachments` parts and an `attachment_fields` JSON array naming their schema paths.

## Poll status and logs

```bash
curl -sS "$API/api/v1/artifacts/$BUILD_ID/status" \
  -H "Authorization: Bearer $VELES_TOKEN"

curl -sS "$API/api/v1/artifacts/$BUILD_ID/log?offset=0" \
  -H "Authorization: Bearer $VELES_TOKEN"
```

Incremental log responses include `X-Log-Offset`. Statuses include queued, building, succeeded, failed, and cancelled.

Queued or building jobs can be cancelled. Failed or cancelled jobs can be retried as a new build ID.

## Download

```bash
curl -fL "$API/api/v1/artifacts/$BUILD_ID/download" \
  -H "Authorization: Bearer $VELES_TOKEN" \
  -OJ
```

One output is returned directly; multiple outputs are assembled into a ZIP.

Authenticated OpenAPI documentation is available at `/api/docs`.
