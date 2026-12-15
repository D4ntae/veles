"""Invoke only the clean CLI, with explicit temporary output paths."""

import subprocess
import sys
from pathlib import Path

import pytest

from buildtools.clean import ownership_marker, prepare_build_directory


CLI = Path(__file__).resolve().parents[2] / "veles.py"


def invoke_clean(root, cache, dist, *extra):
    # Never invoke default cleanup paths in an actual child process.
    assert cache.is_relative_to(root)
    assert dist.is_relative_to(root)
    return subprocess.run(
        [
            sys.executable,
            str(CLI),
            "clean",
            "--cache-dir",
            str(cache),
            "--dist-dir",
            str(dist),
            *extra,
        ],
        cwd=root,
        capture_output=True,
        text=True,
        timeout=10,
    )


def test_clean_cli_removes_only_requested_owned_outputs(output_sandbox):
    root = output_sandbox
    cache = prepare_build_directory(root / "owned-cache")
    dist = prepare_build_directory(root / "owned-dist")
    for path in (cache, dist):
        (path / "old.txt").write_text("old")
    unrelated = root / "keep.txt"
    unrelated.write_text("unrelated")
    result = invoke_clean(root, cache, dist)
    assert result.returncode == 0, result.stderr
    assert result.stderr == ""
    assert result.stdout.count("removed:") == 2
    assert not cache.exists()
    assert not dist.exists()
    assert not ownership_marker(cache).exists()
    assert not ownership_marker(dist).exists()
    assert unrelated.read_text() == "unrelated"
    repeated = invoke_clean(root, cache, dist)
    assert repeated.returncode == 0
    assert repeated.stdout.count("already clean:") == 2


@pytest.mark.parametrize("invalid_kind", ["unowned", "symlink", "file"])
def test_cli_rejection_preserves_both_targets(output_sandbox, invalid_kind):
    root = output_sandbox
    cache = prepare_build_directory(root / "owned-cache")
    sentinel = cache / "keep.txt"
    sentinel.write_text("keep cache")
    dist = root / "invalid-dist"
    if invalid_kind == "unowned":
        dist.mkdir()
        (dist / "keep.txt").write_text("keep distribution")
    elif invalid_kind == "symlink":
        outside = root / "outside"
        outside.mkdir()
        (outside / "keep.txt").write_text("keep distribution")
        dist.symlink_to(outside, target_is_directory=True)
    else:
        dist.write_text("keep distribution")
    result = invoke_clean(root, cache, dist)
    assert result.returncode == 1
    assert result.stderr.startswith("error:")
    assert "Traceback" not in result.stderr
    assert "removed:" not in result.stdout
    assert sentinel.read_text() == "keep cache"
    preserved = dist / "keep.txt" if invalid_kind != "file" else dist
    assert preserved.read_text() == "keep distribution"


def test_cli_parse_failure_does_not_delete_outputs(output_sandbox):
    root = output_sandbox
    cache = prepare_build_directory(root / "owned-cache")
    dist = prepare_build_directory(root / "owned-dist")
    for path in (cache, dist):
        (path / "keep.txt").write_text("keep")
    result = invoke_clean(root, cache, dist, "--not-a-real-option")
    assert result.returncode == 2
    assert "unrecognized arguments" in result.stderr
    assert "Traceback" not in result.stderr
    for path in (cache, dist):
        assert (path / "keep.txt").read_text() == "keep"


def test_cli_deduplicates_identical_targets(output_sandbox):
    root = output_sandbox
    target = prepare_build_directory(root / "owned-output")
    (target / "old.txt").write_text("old")
    result = invoke_clean(root, target, target)
    assert result.returncode == 0, result.stderr
    assert result.stdout.count("removed:") == 1
    assert not target.exists()
