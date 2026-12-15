# Bundled presets

Public preset profiles belong in this directory. The service lists top-level `.toml` profiles by name. Rebuild the Docker image to include changes; no host mount is required.

Everything here ships in the image. Keep payloads, credentials, and private deployment settings out of this directory. Presets never reference a payload file: the service stages the uploaded payload and passes it with `--payload-path`, and CLI users do the same:

```bash
python veles.py build --config deployment/presets/<preset>.toml --payload-path payloads/<payload>
```

## Presets

| Preset | Wraps | Produces | Notes |
| --- | --- | --- | --- |
| `command-line-tool` | A compatible x64 native command-line tool (`.exe` PE) | Self-contained console EXE | Embeds the tool as an AES-encoded resource, maps it with the reflective PE processor, and presents the configured command line before the tool runs. Arsenal: `command_line`, `debugger_detection`, `etw`, `iat_masking`, `unhooking`. Set the full command line in the UI, in `[arsenal.command_line].value`, or with `--payload-command-line`; include the wrapped tool's synthetic `argv[0]`. |
| `powershell-amsi` | x64 raw shellcode (`.bin` or `.raw`) | PowerShell script | Embeds the payload with AES, converts the native loader core to shellcode, and wraps it in the bundled PowerShell launcher. Arsenal: `amsi` in patch mode and `iat_masking`. The AMSI hook activates after the wrapper launches the native loader; it does not prevent initial scanning of the wrapper itself. |

Every preset requires a payload; none of them bundle one. Use only payloads whose behavior you are authorized to test.
