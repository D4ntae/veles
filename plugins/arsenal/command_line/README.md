# Command-line arsenal plugin

This plugin presents a configured command line to a mapped native PE before its entry point runs.

```toml
[plugins]
arsenal = ["command_line"]

[build]
payload_type = "pe"

[arsenal.command_line]
value = 'calculator.exe "7*6"'
```

`value` is the complete Windows command line, including the synthetic `argv[0]`. It is packed into the encrypted runtime instance rather than emitted as a C definition.

The plugin activates during `after_process`, after payload dependencies have been loaded but before `execute`. It combines several compatibility mechanisms:

- updates the process-parameter Unicode command line;
- updates discoverable KernelBase ANSI and Unicode command-line state;
- updates loaded CRT `_acmdln` and `_wcmdln` pointers;
- hooks payload imports of `GetCommandLineA`, `GetCommandLineW`, `__getmainargs`, and `__wgetmainargs` when present.

State is restored by the `after_execute` hook when execution returns. A payload that terminates the process does not return through that hook, but no restoration is needed after process termination.

This is an opt-in, process-global compatibility feature. KernelBase and CRT internals vary between Windows and compatibility-layer versions, so the payload-local import hooks provide the most deterministic path for supported native CRT startup routines. Raw shellcode payloads are not supported.
