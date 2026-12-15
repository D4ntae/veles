# Testing gaps and evidence boundaries

## Newly covered infrastructure behavior

- The subprocess runner receives literal arguments (including spaces and shell
  metacharacters), respects its working directory, removes inherited make flags,
  and preserves unrelated environment settings without modifying the parent.
- Harmless real children exercise nonzero exit status, stdout/stderr capture,
  quiet and verbose modes, empty output, and roughly 130 KiB of output. That size
  crosses ordinary pipe-buffer sizes; it is not a resource-exhaustion test.
- Missing executables surface as OS exceptions; invalid job counts fail before
  spawning. These tests cover the runner API, not clean user-facing build errors.
- Verbose stdout handles are explicitly closed. The first integration run found
  four resource-warning failures before that leak was fixed. Unexpected resource
  warnings remain errors; the tests do not suppress them.
- The real `veles.py clean` command removes only explicitly selected temporary
  owned paths, reports expected user errors without tracebacks, validates both
  targets before deleting either, rejects unknown options, and deduplicates
  identical targets. Tests never invoke default cleanup paths in a real child.
- Six targeted mutation checks confirm that the existing assertions detect six
  specific broken safeguards. Mutations are applied to disposable minimal copies,
  never the working tree. A passing baseline is mandatory; infrastructure errors
  and timeouts do not count as detected mutants.
- Host-compiled integration harnesses execute the actual AES and compression C
  decoders. They verify Python-encoder/C-decoder round trips across boundary and
  randomized inputs and reject representative malformed artifacts.
- An ASan/UBSan harness executes the PDF delivery fetcher and verifies payload
  extraction for one-byte and multi-byte payloads; it detects the former
  out-of-bounds diagnostic read for one-byte payloads.
- A separate harness proves the C and Python djb2A-derived environment keying
  paths produce identical AES keys and that the C decoder restores the original
  plaintext through the domain-keying XOR derivation.
- Deployment service unit tests cover settings validation (including non-finite
  timeouts), token revocation on password change, queue limits, restart
  recovery, log truncation, symlink rejection for build outputs, malformed
  non-ASCII bearer tokens, recovered job-id validation, and rejection of
  profiles that point managed file fields at arbitrary host files.

## Still unverified

1. **Most C runtime behavior.** Native execution currently covers only the AES
   and compression pipeline decoders, AES environment keying, and the PDF
   delivery fetcher, through Linux host shims. There are no sanitizer runs of
   the loader core, ownership, thread-safety, Windows ABI, or full-runtime
   execution tests.
2. **Broad plugin composition and runtime execution.** Docker smoke coverage now
   submits the bundled command-line preset, runs preflight and a real native build,
   and downloads its output. Other plugin combinations, providers, output formats,
   and execution of the resulting Windows artifact remain unverified.
3. **Full rebuild failure preservation.** Publication rollback is tested; the
   whole rebuild lifecycle is not. Clean-command integration must not be mistaken
   for build-command integration.
4. **Timeouts, cancellation, and orphaned descendants.** The runner still has no
   timeout policy, bounded log retention, or explicit process-tree cancellation
   contract. Ordinary completed child-process tests do not establish these.
   No intentionally hung children are launched by the suite.
5. **Concurrent commands.** Workspace isolation/locking/rejection must be defined
   before claiming a concurrency guarantee. Publication requires serialization.
6. **Filesystem interruption and real failure modes.** Injected copy/rename errors
   test control flow, not power-loss durability, every filesystem's rename
   semantics, or races between validation and use. Clean is not a transactional
   deletion operation if an OS error happens after deleting the first target.
7. **Broad mutation resistance.** Six hand-selected mutants are a smoke check,
   not proof that arbitrary broken implementations will be detected.
8. **Platform coverage.** CI targets Linux with Python 3.11 and 3.14. Executable
   script runner fixtures explicitly skip non-POSIX hosts. No Windows/macOS
   runtime support or native toolchain compatibility is established.

These limitations remain explicit rather than hidden behind skipped integration
features or tests that mock away the behavior being claimed.
