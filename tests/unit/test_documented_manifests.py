"""creating-plugins/manifest.md: strict metadata, defaults, and required fields.

Only synthetic metadata is parsed; no plugin implementation is loaded.
"""

import pytest

from buildtools.errors import VelesError
from buildtools.plugins.manifest import load_manifest


@pytest.fixture
def package(tmp_path):
    directory = tmp_path / "audit_marker"
    directory.mkdir()
    return directory


def test_documented_manifest_example(package):
    (package / "plugin.toml").write_text(
        '[plugin]\nname = "Diagnostics"\ndescription = "Record bounded diagnostic events."\n',
        encoding="utf-8",
    )
    manifest = load_manifest(package)
    assert manifest.name == "Diagnostics"
    assert manifest.description == "Record bounded diagnostic events."


def test_omitted_name_is_derived_from_directory(package):
    (package / "plugin.toml").write_text(
        '[plugin]\ndescription = "Example"\n', encoding="utf-8"
    )
    assert load_manifest(package).name == "Audit Marker"


@pytest.mark.parametrize(
    "text,message",
    [
        ('[plugin]\nname = "Example"\n', "description must be a non-empty string"),
        ('[plugin]\ndescription = ""\n', "description must be a non-empty string"),
        ("[plugin]\ndescription = 3\n", "description must be a non-empty string"),
        ('[plugin]\nname = ""\ndescription = "Example"\n', "name must be a string"),
        ('[plugin]\nname = 3\ndescription = "Example"\n', "name must be a string"),
        ('[plugin]\ndescription = "Example"\nextra = true\n', "unknown field"),
        ('[plugin]\ndescription = "Example"\n[extra]\n', "unknown section"),
        ('plugin = "not a table"\n', "requires [plugin]"),
        ("", "requires [plugin]"),
    ],
)
def test_manifest_strictness(package, text, message):
    (package / "plugin.toml").write_text(text, encoding="utf-8")
    with pytest.raises(VelesError) as error:
        load_manifest(package)
    assert message in str(error.value)


def test_every_package_requires_manifest(package):
    with pytest.raises(VelesError, match="plugin manifest not found"):
        load_manifest(package)
