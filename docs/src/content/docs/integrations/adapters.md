---
title: "C2 adapter examples"
description: "Install and study the Adaptix and Cobalt Strike integrations."
sidebar:
  order: 5
---

The repository contains two schema-driven integrations. Both authenticate to the same deployment API and expose Config, Generate, and Build status workflows.

## Adaptix service extender

Path: `integrations/adaptix-service/`

The Adaptix client script cannot open sockets. It sends service calls to an in-process Go teamserver plugin, which performs API requests and returns JSON to the client.

Build and test:

```bash
cd integrations/adaptix-service
make                       # host-built teamserver
# or: make docker          # Docker-built teamserver
go test ./...
node test_veles_axs.mjs
```

Register the generated `dist/config.yaml` in the Adaptix teamserver profile:

```yaml
extenders:
  - "/absolute/path/to/adaptix-service/dist/config.yaml"
```

Restart the teamserver and verify `Service 'veles' loaded`, then reconnect the client and choose **Veles → Open workspace**.

The shared object must match the teamserver’s Go version, `GOEXPERIMENT`, and `axc2` version. Use the Makefile’s `server-axc2` check before diagnosing runtime load failures.

## Cobalt Strike client integration

Path: `integrations/cobaltstrike/`

The Cobalt Strike 4.10 integration connects directly from each operator workstation to the Veles API. Keep `veles.cna` and `veles-http.jar` together.

```bash
cd integrations/cobaltstrike
make
```

Load `veles.cna` through **Cobalt Strike → Script Manager**, then open **Veles → Open workspace**. The Java helper targets Java 11.

`veles.properties` stores only the URL and username. Passwords and tokens stay in the client process. Downloads stream to the path selected by the operator.

The integration can use a local payload or generate a Beacon payload from an existing listener before submitting the Veles build.

## Choosing an adapter

Use the Adaptix service when network calls must occur in the teamserver plugin. Use the Cobalt Strike adapter when each workstation can reach the Veles API directly. In either case, restrict the API network path and use HTTPS.
