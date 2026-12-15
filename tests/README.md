# Infrastructure contract tests

These tests cover general configuration validation, directory ownership, and
staged text-file publication, strict manifest metadata, and utility-command
contracts. They also exercise the subprocess runner with harmless Python child
programs, not make or a compiler. They do not import real plugins, invoke
providers or compilers, access the network, or build/run payloads. C runtime
behavior and concurrent build behavior are not covered by this suite.

## Run

Requires Python 3.11 or later:

```sh
python -m venv .venv-tests
.venv-tests/bin/python -m pip install -r requirements-dev.txt
.venv-tests/bin/python -m pytest
.venv-tests/bin/python -m ruff check tests
.venv-tests/bin/python -m ruff format --check tests
```

Optional focused coverage report:

```sh
.venv-tests/bin/python -m pytest \
  --cov=buildtools.clean --cov=buildtools.publication \
  --cov=buildtools.config --cov=buildtools.schema \
  --cov-branch --cov-report=term-missing
```

Coverage is diagnostic, not a repository-wide quality score. No broad percentage
threshold is imposed. Prefer explicit contracts and realistic failure cases over
executing every branch for its own sake.

## Documentation contracts

See [DOCUMENTATION_AUDIT.md](DOCUMENTATION_AUDIT.md) for the claim-to-test map,
resolved defects, and audit scope. `test_documented_*.py` references the
documentation behind its assertions. The three original expected failures are
now ordinary passing regression tests after fixes to secret redaction and SDK
directory validation.

```sh
.venv-tests/bin/python -m pytest tests/unit/test_documented_*.py -q
```

## Targeted mutation checks

```sh
.venv-tests/bin/python tests/check_mutations.py
```

This checks six explicit regressions: accepting unowned output directories,
accepting symlink components, skipping rollback, deleting a recovery backup,
leaking falsy secrets, and accepting files as SDK directories. It first requires
a passing baseline, then changes **disposable copies only** and verifies that
the corresponding regression tests fail. The working tree is never mutated.
Timeouts, collection/setup errors, skipped tests, and import errors are invalid
runs, not detected mutations. Each pytest child has a 30-second timeout.

This is a mutation smoke check, not exhaustive mutation testing or a general
mutation score. See [TESTING_GAPS.md](TESTING_GAPS.md) for what remains unverified.

## Design rules

- All filesystem writes happen under pytest's `tmp_path`.
- Destructive-operation tests use `output_sandbox`, which substitutes the
  repository, cache, distribution, and home policy roots. Integration children
  apply equivalent substitutions before performing operations.
- Use small artificial schemas and harmless text files, not real build profiles.
- Inject failures at copy/rename/cleanup boundaries. Do not depend on disk
  exhaustion, permission tricks, timing, or sleeps.
- Assert preserved file contents and returned paths, not just exception types.
- Publication rollback failure must retain the recoverable previous directory.
- Assertions should survive internal refactoring; avoid mocking private helpers.
- Expected warnings must be explicitly captured; unexpected warnings fail tests.
- Existing planning side effects are not mocked away or declared fixed here.
- Add concurrency tests only after isolation/locking/rejection semantics are
  defined. The existing publication function requires caller serialization.

`unit/` exercises contracts in process. `integration/` checks ownership,
publication, and the real clean CLI across fresh interpreters; those calls have
explicit subprocess timeouts. Runner tests invoke small executable Python
fixtures on Linux and exercise quiet/verbose output, nonzero status, missing
executables, literal arguments, and environment isolation. They do not establish
that the runner itself can time out or cancel a process tree.

CI runs the suite and mutation checks on Python 3.11 and 3.14. It installs only
`requirements-dev.txt`, keeping tests independent of native/runtime dependencies.
