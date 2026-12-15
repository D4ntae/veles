# NTDLL unhooking arsenal plugin

This plugin restores a pristine copy of ntdll over the loaded module so the syscall stubs no longer contain third-party (EDR/AV) hooks. It runs at the very start of the loader lifecycle via the `after_initialize` hook with order `-100`, before every other arsenal hook.

## Selection

```toml
[plugins]
arsenal = ["unhooking"]

[arsenal.unhooking]
mode = "known_dlls"
```

## Modes

| Mode | Source of the clean image |
| --- | --- |
| `known_dlls` | Opens the `\KnownDlls\ntdll.dll` section object kept by the object manager and maps a view of it. No file system access is involved, and the bytes are pristine by construction. |
| `disk` | Opens a file on disk (by default `C:\Windows\System32\ntdll.dll`, override with `path`), wraps it in an `SEC_IMAGE` section, and maps a view. The kernel applies the image layout and relocations. |
| `none` | Disabled (default). No hook is registered and only the hash defines are emitted. |

```toml
[arsenal.unhooking]
mode = "disk"
path = 'C:\Windows\System32\ntdll.dll'
```

## Behavior

1. Locates the loaded ntdll by walking the PEB module list (hash lookup, no API calls).
2. Obtains a pristine image view using the selected mode. `NtOpenSection`, `NtCreateFile`, `NtUnmapViewOfSection`, and `NtFlushInstructionCache` are routed through the build's syscall strategy (`build.syscalls`) like every other Nt call; their djb2 hashes are computed by `plugin.py` and injected as defines.
3. Validates that the clean image is the same build as the loaded one (`TimeDateStamp`, `SizeOfImage`, and `.text` layout) and validates relocation records that target `.text`.
4. Uses direct protection syscalls to flip the loaded `.text` section to `PAGE_READWRITE`, copies and relocates it without making any calls while ntdll is non-executable, restores the original protection with a direct syscall, and then flushes the instruction cache.
5. Unmaps the clean view and closes all handles.

Only the `.text` section is restored. Data sections, loaded state, and the PEB entry stay untouched, so every absolute reference in the process remains valid while all syscall stubs are clean.

## Failure behavior

Failures are reported through the standard `Result` contract and logged with `DLOG_RESULT` in debug builds, but they do not stop the loader; the payload continues to run with whatever hooks were present. A build mismatch between the clean image and the loaded module intentionally fails before any byte is written.
