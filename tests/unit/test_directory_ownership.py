from pathlib import Path

import pytest

from buildtools.clean import (
    clean_build_directory,
    ownership_marker,
    prepare_build_directory,
    resolve_build_dir,
    validate_build_directory,
)


def test_validation_does_not_claim_missing_directory(output_sandbox):
    target = output_sandbox / "custom"
    assert validate_build_directory(target) == target
    assert not target.exists()
    assert not ownership_marker(target).exists()


@pytest.mark.parametrize("exists", [False, True])
def test_prepare_claims_directory_idempotently(output_sandbox, exists):
    target = output_sandbox / "custom"
    if exists:
        target.mkdir()
    assert prepare_build_directory(target) == target
    marker = ownership_marker(target)
    original_marker = marker.read_bytes()
    sentinel = target / "keep.txt"
    sentinel.write_text("keep")
    assert prepare_build_directory(target) == target
    assert sentinel.read_text() == "keep"
    assert marker.read_bytes() == original_marker
    assert marker.parent == target.parent
    assert marker not in target.iterdir()


@pytest.mark.parametrize(
    "operation",
    [validate_build_directory, prepare_build_directory, clean_build_directory],
)
def test_unowned_populated_directory_is_never_adopted(output_sandbox, operation):
    target = output_sandbox / "custom"
    target.mkdir()
    sentinel = target / "keep.txt"
    sentinel.write_text("irreplaceable")
    with pytest.raises(ValueError, match="unowned"):
        operation(target)
    assert sentinel.read_text() == "irreplaceable"
    assert not ownership_marker(target).exists()


@pytest.mark.parametrize("name", ["cache", "dist", "cache/nested"])
def test_conventional_output_can_be_cleaned(output_sandbox, name):
    target = output_sandbox / name
    target.mkdir(parents=True)
    (target / "old.txt").write_text("old")
    assert clean_build_directory(target) is True
    assert not target.exists()


def test_clean_owned_directory_and_marker(output_sandbox):
    target = prepare_build_directory(output_sandbox / "custom")
    (target / "nested").mkdir()
    (target / "nested" / "file.txt").write_text("old")
    assert clean_build_directory(target) is True
    assert not target.exists()
    assert not ownership_marker(target).exists()
    assert clean_build_directory(target) is False


@pytest.mark.parametrize(
    "marker_kind", ["text", "directory", "symlink", "dangling-symlink"]
)
def test_invalid_marker_prevents_deletion(output_sandbox, marker_kind):
    target = output_sandbox / "custom"
    target.mkdir()
    sentinel = target / "keep.txt"
    sentinel.write_text("keep")
    marker = ownership_marker(target)
    if marker_kind == "text":
        marker.write_text("not an ownership marker")
    elif marker_kind == "directory":
        marker.mkdir()
    else:
        referent = output_sandbox / "referent"
        if marker_kind == "symlink":
            referent.write_text("anything")
        marker.symlink_to(referent)
    with pytest.raises(ValueError, match="ownership marker"):
        clean_build_directory(target)
    assert sentinel.read_text() == "keep"


@pytest.mark.parametrize("nested", [False, True])
def test_symlink_components_are_rejected(output_sandbox, nested):
    actual = output_sandbox / "actual"
    actual.mkdir()
    (actual / "keep.txt").write_text("keep")
    link = output_sandbox / "link"
    link.symlink_to(actual, target_is_directory=True)
    with pytest.raises(ValueError, match="symbolic-link"):
        clean_build_directory(link / "nested" if nested else link)
    assert (actual / "keep.txt").read_text() == "keep"


@pytest.mark.parametrize("which", ["root", "parent", "home"])
def test_protected_directories_cannot_be_cleaned(output_sandbox, which):
    target = {
        "root": output_sandbox,
        "parent": output_sandbox.parent,
        "home": Path.home(),
    }[which]
    sentinel = target / "keep.txt"
    sentinel.write_text("keep")
    with pytest.raises(ValueError, match="protected"):
        clean_build_directory(target)
    assert sentinel.read_text() == "keep"


def test_regular_file_is_not_an_output_directory(output_sandbox):
    target = output_sandbox / "file.txt"
    target.write_text("keep")
    with pytest.raises(ValueError, match="not a directory"):
        clean_build_directory(target)
    assert target.read_text() == "keep"


def test_failed_deletion_retains_ownership_and_files(output_sandbox, monkeypatch):
    from buildtools import clean

    target = prepare_build_directory(output_sandbox / "custom")
    sentinel = target / "keep.txt"
    sentinel.write_text("keep")

    def fail_removal(path):
        raise OSError("injected deletion failure")

    monkeypatch.setattr(clean.shutil, "rmtree", fail_removal)
    with pytest.raises(OSError, match="injected deletion failure"):
        clean_build_directory(target)
    assert sentinel.read_text() == "keep"
    assert ownership_marker(target).is_file()


def test_relative_paths_use_sandbox_root(output_sandbox):
    assert resolve_build_dir(Path("custom")) == output_sandbox / "custom"


def test_deleting_owned_directory_does_not_follow_child_symlinks(output_sandbox):
    outside = output_sandbox / "outside"
    outside.mkdir()
    sentinel = outside / "keep.txt"
    sentinel.write_text("keep")
    target = prepare_build_directory(output_sandbox / "custom")
    (target / "link").symlink_to(outside, target_is_directory=True)
    clean_build_directory(target)
    assert sentinel.read_text() == "keep"
