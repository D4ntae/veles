---
title: "Troubleshooting"
description: "Resolve common toolchain, configuration, build, and service failures."
sidebar:
  order: 1
---

## Configuration fails before planning

**Unknown key or table:** check spelling and confirm that the plugin owning the field is selected.

**Missing `[plugins]` entry:** delivery, processor, injection, and output are required strings. Arsenal must be an array; pipeline stages must be an array.

**Processor mismatch:** choose an installed processor whose metadata includes the configured `build.payload_type`.

**Output mismatch:** align `payload.format` with the selected output plugin’s accepted formats. Use `plugin list` and the generated schema to verify the selected IDs and accepted formats.

## `doctor` reports missing tools

Confirm the base LLVM 22/xwin toolchain first. Then inspect the selected provider, generator, signing, or packaging plugin named by the failure. Docker deployments may require bind mounts for large optional assets.

## `plan` succeeds but build fails

A plan does not execute generators or compile code. Re-run with verbosity:

```bash
python veles.py build --config build.toml -v --no-color
```

Check the first failing command, not only the final summary. Preserve the profile and complete output.

Common causes include an invalid input file, failed plugin-specific capacity or format validation, a missing generator tool, incompatible native source changes, or a provider conversion failure.

## External encoding is not reproducible

`encode-payload` requires reproducible preparation. Configure the fixed values documented by the selected stage, or use the normal artifact build so Veles can carry generated instance values into the loader.

## Service will not start

- Initial username/password are required for an empty database.
- Passwords must contain at least 12 characters.
- The build workspace must contain `veles.py`.
- Timeout, poll interval, and token TTL must be positive.
- Another process may hold `<data-dir>/service.lock`.

Do not delete the lock file to bypass a live owner; stop the competing process or give the instance a separate data/workspace pair.

## API build returns 400 or 422

- `400`: malformed request, invalid TOML/JSON, missing source selection, invalid attachment mapping, or schema constraint failure.
- `422`: `veles.py plan` could not resolve the materialized profile, or preflight timed out.

Read the structured detail and included preflight output.

## Successful build cannot be downloaded

The download endpoint requires `status = succeeded` and at least one regular file in the job’s `dist/` directory. Check the job log and persistent data volume if metadata says succeeded but outputs are missing.
