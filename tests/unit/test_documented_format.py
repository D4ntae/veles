"""cli/development-commands.md: tracked files, check-only mode, clang-format.

The process boundary is stubbed: these tests verify command selection/arguments,
not clang-format's own formatting algorithm.
"""

import subprocess

import pytest

from buildtools.commands import format as command
from buildtools.errors import VelesError


@pytest.mark.parametrize("check", [False, True])
def test_only_existing_tracked_native_files_are_passed(tmp_path, monkeypatch, check):
    tracked = tmp_path / "tracked source.c"
    tracked.write_text("original text")
    header = tmp_path / "api.h"
    header.write_text("header text")
    untracked = tmp_path / "untracked.c"
    untracked.write_text("untracked text")
    monkeypatch.setattr(command, "ROOT", tmp_path)
    monkeypatch.delenv("CLANG_FORMAT", raising=False)
    monkeypatch.setattr(command.shutil, "which", lambda name: "/fake/clang-format")
    calls = []

    def run(argv, **kwargs):
        calls.append((argv, kwargs))
        if argv[0] == "git":
            return subprocess.CompletedProcess(
                argv, 0, stdout=b"tracked source.c\0api.h\0deleted.c\0", stderr=b""
            )
        return subprocess.CompletedProcess(argv, 0)

    monkeypatch.setattr(command.subprocess, "run", run)
    assert command.run(["--check"] if check else []) == 0
    git_argv, git_options = calls[0]
    assert git_argv[:3] == ["git", "ls-files", "-z"]
    assert {"*.c", "*.h"} <= set(git_argv)
    assert git_options["cwd"] == tmp_path
    formatter_argv, options = calls[1]
    expected_options = ["--dry-run", "--Werror"] if check else ["-i"]
    assert formatter_argv == [
        "/fake/clang-format",
        *expected_options,
        str(tracked),
        str(header),
    ]
    assert options["cwd"] == tmp_path
    if check:
        assert "-i" not in formatter_argv
    assert tracked.read_text() == "original text"
    assert untracked.read_text() == "untracked text"


def test_missing_formatter_reports_requirement(monkeypatch):
    monkeypatch.delenv("CLANG_FORMAT", raising=False)
    monkeypatch.setattr(command.shutil, "which", lambda name: None)
    with pytest.raises(VelesError, match="clang-format executable not found"):
        command.run(["--check"])
