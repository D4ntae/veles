# Documentation contract audit

## Scope

The executable contract suite compares configuration, metadata, filesystem, and
utility-command claims against tests. A later source audit also reviewed every
page under `docs/src/content/docs/`, the root README, bundled plugin manifests and
Python plans, presets, provider metadata, CLI help, and generated-site links.

The executable tests use synthetic schemas, temporary directories, text files,
and stubbed external process boundaries. They do not prove native payload
execution, security-product behavior, or every deployment runtime claim. The
source audit verifies that examples name and configure code currently present in
the checkout; it is not a substitute for executing generated Windows artifacts.

The initial contract audit recorded the gaps below as strict expected failures.
Both implementation defects have since been fixed without weakening the
assertions or changing the documentation claims.

## Supported claims covered by tests

| Documentation | Claim | Evidence |
| --- | --- | --- |
| [Configuration overview](../docs/src/content/docs/configuration/index.md) | Defaults < TOML < CLI; summaries record provenance | `test_config.py::test_precedence_and_provenance`; `test_documented_config.py::test_required_field_can_be_supplied_only_by_cli` |
| Configuration overview | Required values can be supplied by TOML or CLI | `test_config.py::test_required_value_is_not_optional`; `test_documented_config.py::test_required_field_can_be_supplied_only_by_cli` |
| [build.toml reference](../docs/src/content/docs/configuration/build-toml.md) | Configuration outside the selected schema is rejected | `test_documented_config.py::test_unselected_schema_configuration_is_rejected` |
| [Validation](../docs/src/content/docs/configuration/validation.md) | Unknown keys/tables, wrong types, bounds, and constraints are rejected | `test_config.py`; `test_schema.py` |
| [Manifest/schema reference](../docs/src/content/docs/creating-plugins/manifest.md) | A manifest is required; description is required; omitted name derives from directory; unknown sections/fields are errors | `test_documented_manifests.py` |
| Manifest/schema reference | C macro collisions are errors and `VELES_PLUGIN_` is reserved | `test_documented_config.py::test_combined_schema_rejects_duplicate_c_macro_owners`; `test_reserved_presence_macro_prefix_is_rejected` |
| Manifest/schema reference | UI visibility does not replace validation | `test_schema.py::test_ui_visibility_does_not_disable_validation` |
| [Utility commands](../docs/src/content/docs/cli/development-commands.md) | `clean` needs no profile and removes default or explicitly selected output directories | `test_documented_clean.py` |
| Utility commands | Formatter targets existing tracked native files; `--check` uses non-mutating formatter options; clang-format is required | `test_documented_format.py` (stubbed process boundary, not the real formatter) |
| [Installation](../docs/src/content/docs/start-here/installation.md) / [doctor](../docs/src/content/docs/cli/doctor.md) | SDK/CRT checks use the default home-based location; missing paths are reported | `test_documented_prerequisites.py` |
| [Build lifecycle](../docs/src/content/docs/cli/build.md) | Previous distribution is retained when replacement fails | `test_publication.py` tests the publication layer only, not the full rebuild command |

## Resolved gaps

### DOC-001 (fixed): Secret redaction depended on truthiness

**Claim:** [CLI overview](../docs/src/content/docs/cli/index.md) says secrets are
shown only as `(set)`. The schema reference describes `secret` as redacting the
value from summaries, without restricting it to string fields.

**Original defect:** `buildtools/config.py::print_config` checked
`config_field.secret and value`, exposing integer `0` and boolean `False`.

**Fix:** Empty strings and `None` display as `(not set)`; all other secret values
display as `(set)`, regardless of truthiness.

**Reproducer:** `test_documented_config.py::test_all_populated_secret_values_are_redacted`
(two parameter cases).

**Limit:** This is a generic schema edge case. The audit does not claim that a
currently bundled password field leaks a non-empty string; string redaction is
covered by passing tests.

### DOC-002 (fixed): SDK/CRT layout checks accepted regular files

**Claim:** The installation guide requires the xwin SDK and CRT layout, and the
validation/doctor guides say that layout is checked. Include and library paths
must be directories for that layout to be usable.

**Original defect:** `buildtools/tools.py::check_xwin` used `path.exists()`, so
text files at every required path made all layout entries report `ok`.

**Fix:** Each required path must satisfy `path.is_dir()`.

**Reproducer:**
`test_documented_prerequisites.py::test_files_are_not_a_valid_sdk_directory_layout`.

**Limit:** The passing layout test establishes only directory presence, not the
completeness or usability of SDK contents. No real compiler is invoked.

## Regression status

The three original reproducer cases are now ordinary passing regression tests;
the expected-failure markers have been removed. Additional tests preserve the
existing `(not set)` behavior for unset and empty secrets.

Run the documentation contracts with:

```sh
python -m pytest tests/unit/test_document*.py -q
```

Passing these contracts is not a claim of complete documentation compliance.

## Full documentation source audit

The page-by-page audit corrected the following documentation defects:

- replaced nonexistent plugin IDs and fields (`embedded`, `direct`, `zlib`,
  `pe_loader`, archive/application wrappers, and similar placeholders) with
  examples from the bundled plugin packages;
- added a current plugin inventory and category pages that document real schemas,
  hooks, tools, generators, compatibility, and output behavior;
- corrected pipeline order and configuration to the bundled
  `compression`-then-`aes` stages;
- corrected the Docker installation page, which contradicted the checked-in
  presets by claiming the Profile menu would be empty;
- corrected path-resolution guidance and removed references to output plugins
  that are not present in the checkout;
- corrected the runtime-hook table: after-execute retains entry-point and mapped
  region fields while the decoded buffer is cleared;
- fixed introductory copy errors and clarified optional signing dependencies;
- added the missing favicon that caused one broken link on every generated page.

The complete example profiles used by the first-build and pipeline guides were
also passed through `veles.py plan`. The bundled presets were independently
planned, and all discovered plugins passed `plugin validate --all`.

## Important non-findings

- Current build documentation promises `plan` does not compile or run generators;
  it does **not** explicitly promise zero filesystem writes. The known preparation
  side effects should not be presented as a disproven read-only promise.
- These tests do not prove that `plan` is an authoritative check of every later
  build failure, nor that `doctor` proves a native build will succeed. The doctor
  page explicitly disclaims that latter guarantee.
- No concurrency or end-to-end rebuild guarantee is inferred from passing
  publication-layer tests.
- Planning and static plugin validation do not prove that generated Windows
  artifacts execute correctly.
