from pathlib import Path

import pytest

from buildtools import publication
from buildtools.clean import ownership_marker, prepare_build_directory


@pytest.fixture
def publication_case(output_sandbox):
    target = prepare_build_directory(output_sandbox / "published")
    (target / "old.txt").write_text("previous")
    source = output_sandbox / "source.txt"
    source.write_text("replacement")
    return target, source


def assert_previous_preserved(target):
    assert {p.name for p in target.iterdir()} == {"old.txt"}
    assert (target / "old.txt").read_text() == "previous"


def workspaces(target):
    return list(target.parent.glob(f".{target.name}-publish-*"))


def test_publish_replaces_whole_directory_and_returns_paths(publication_case):
    target, source = publication_case
    result = publication.publish_files(target, iter([(source, Path("nested/new.txt"))]))
    assert result == (target / "nested/new.txt",)
    assert result[0].read_text() == "replacement"
    assert not (target / "old.txt").exists()
    assert ownership_marker(target).is_file()
    assert not workspaces(target)
    assert source.read_text() == "replacement"


def test_publish_to_missing_directory(output_sandbox):
    target = output_sandbox / "new"
    source = output_sandbox / "source.txt"
    source.write_text("text")
    publication.publish_files(target, [(source, Path("new.txt"))])
    assert (target / "new.txt").read_text() == "text"


@pytest.mark.parametrize(
    "destination",
    [
        Path("/absolute.txt"),
        Path("../escape.txt"),
        Path("nested/../../escape.txt"),
        Path("."),
    ],
)
def test_invalid_destination_preserves_previous(publication_case, destination):
    target, source = publication_case
    with pytest.raises(ValueError, match="invalid publication destination"):
        publication.publish_files(target, [(source, destination)])
    assert_previous_preserved(target)
    assert not workspaces(target)


@pytest.mark.parametrize(
    "destinations",
    [("same", "same"), ("parent", "parent/child"), ("parent/child", "parent")],
)
def test_conflicting_destinations_preserve_previous(publication_case, destinations):
    target, source = publication_case
    with pytest.raises(ValueError, match="conflicting"):
        publication.publish_files(
            target, [(source, Path(name)) for name in destinations]
        )
    assert_previous_preserved(target)
    assert not workspaces(target)


@pytest.mark.parametrize(
    "kind", ["missing", "directory", "inside-target", "symlink-inside-target"]
)
def test_invalid_sources_preserve_previous(publication_case, kind):
    target, source = publication_case
    if kind == "missing":
        source = source.with_name("missing.txt")
    elif kind == "directory":
        source = target.parent
    elif kind == "inside-target":
        source = target / "old.txt"
    else:
        source = target.parent / "link.txt"
        source.symlink_to(target / "old.txt")
    with pytest.raises(ValueError, match="source file"):
        publication.publish_files(target, [(source, Path("new.txt"))])
    assert_previous_preserved(target)
    assert not workspaces(target)


def test_later_validation_failure_does_not_partially_publish(publication_case):
    target, source = publication_case
    with pytest.raises(ValueError):
        publication.publish_files(
            target,
            [
                (source, Path("new.txt")),
                (source.with_name("missing"), Path("other.txt")),
            ],
        )
    assert_previous_preserved(target)


def test_partial_copy_failure_preserves_previous(publication_case, monkeypatch):
    target, source = publication_case

    def fail_copy(src, dst):
        dst.write_text("partial")
        raise OSError("injected copy failure")

    monkeypatch.setattr(publication.shutil, "copy2", fail_copy)
    with pytest.raises(OSError, match="injected copy failure"):
        publication.publish_files(target, [(source, Path("new.txt"))])
    assert_previous_preserved(target)
    assert not workspaces(target)


@pytest.mark.parametrize("failure", ["backup", "commit", "rollback"])
def test_rename_failures_preserve_previous_copy(publication_case, monkeypatch, failure):
    target, source = publication_case
    original_rename = Path.rename

    def fail_selected_rename(path, destination):
        if failure == "backup" and path == target:
            raise OSError("injected backup failure")
        if failure in {"commit", "rollback"} and path.name == "replacement":
            raise OSError("injected commit failure")
        if failure == "rollback" and path.name == "previous":
            raise OSError("injected rollback failure")
        return original_rename(path, destination)

    monkeypatch.setattr(Path, "rename", fail_selected_rename)
    expected = (
        "previous files preserved at"
        if failure == "rollback"
        else f"injected {failure} failure"
    )
    with pytest.raises(OSError, match=expected) as error:
        publication.publish_files(target, [(source, Path("new.txt"))])
    if failure == "rollback":
        assert not target.exists()
        [workspace] = workspaces(target)
        backup = workspace / "previous"
        assert_previous_preserved(backup)
        assert str(backup) in str(error.value)
    else:
        assert_previous_preserved(target)
        assert not workspaces(target)


def test_cleanup_failure_warns_without_invalidating_commit(
    publication_case, monkeypatch
):
    target, source = publication_case

    def fail_cleanup(path):
        raise OSError("injected cleanup failure")

    monkeypatch.setattr(publication.shutil, "rmtree", fail_cleanup)
    with pytest.warns(UserWarning, match="could not remove publication workspace"):
        result = publication.publish_files(target, [(source, Path("new.txt"))])
    assert result == (target / "new.txt",)
    assert result[0].read_text() == "replacement"
    [workspace] = workspaces(target)
    assert_previous_preserved(workspace / "previous")


def test_invalid_publication_does_not_claim_missing_target(output_sandbox):
    target = output_sandbox / "new"
    with pytest.raises(ValueError):
        publication.publish_files(
            target, [(output_sandbox / "missing", Path("file.txt"))]
        )
    assert not target.exists()
    assert not ownership_marker(target).exists()
