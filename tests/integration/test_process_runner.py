"""Real, harmless child processes exercise the runner, not a native toolchain."""

import json
import os
import sys
from pathlib import Path

import pytest

from buildtools.runner import run_make


@pytest.fixture
def child(tmp_path):
    if os.name != "posix":
        pytest.skip("Executable-script fixture targets the supported Linux host")
    executable = tmp_path / "child with spaces"
    source = Path(__file__).resolve().parents[1] / "fixtures" / "process_stub.py"
    executable.write_text(
        f"#!{sys.executable}\n" + source.read_text(), encoding="utf-8"
    )
    executable.chmod(0o700)
    return executable


@pytest.mark.parametrize("verbosity", [0, 1, 2])
def test_arguments_cwd_and_environment(child, tmp_path, monkeypatch, verbosity, capsys):
    for key in ("GNUMAKEFLAGS", "MAKEFLAGS", "MAKEOVERRIDES", "MFLAGS"):
        monkeypatch.setenv(key, "must not reach child")
    monkeypatch.setenv("VELES_TEST_CHILD_MODE", "inspect")
    monkeypatch.setenv("VELES_TEST_SENTINEL", "preserve ordinary environment")
    # Metacharacters must be passed as literal arguments, never shell input.
    makefile = tmp_path / "input file; $(not-a-command).mk"
    result = run_make(str(child), makefile, tmp_path, verbosity, jobs=3)
    assert result.returncode == 0
    state = json.loads(result.output)
    assert state["argv"] == ["-j3", "-f", str(makefile), "all"]
    assert Path(state["cwd"]) == tmp_path
    assert all(value is None for value in state["make_environment"].values())
    assert state["sentinel"] == "preserve ordinary environment"
    assert os.environ["MAKEFLAGS"] == "must not reach child"
    captured = capsys.readouterr()
    if verbosity < 2:
        assert captured.out == captured.err == ""
    else:
        assert "preserve ordinary environment" in captured.out


@pytest.mark.parametrize("verbosity", [0, 1, 2])
def test_nonzero_exit_preserves_diagnostics(
    child, tmp_path, monkeypatch, verbosity, capsys
):
    monkeypatch.setenv("VELES_TEST_CHILD_MODE", "fail")
    result = run_make(str(child), tmp_path / "unused.mk", tmp_path, verbosity)
    assert result.returncode == 7
    assert "child stdout" in result.output
    assert "child stderr" in result.output
    captured = capsys.readouterr()
    assert "child stdout" in captured.out
    assert "child stderr" in captured.out + captured.err


@pytest.mark.parametrize("verbosity", [0, 2])
def test_output_is_not_lost(child, tmp_path, monkeypatch, verbosity, capsys):
    monkeypatch.setenv("VELES_TEST_CHILD_MODE", "output")
    result = run_make(str(child), tmp_path / "unused.mk", tmp_path, verbosity)
    assert result.returncode == 0
    lines = result.output.splitlines()
    assert len(lines) == 1024
    assert lines[0] == "0000:" + "x" * 128
    assert lines[-1] == "1023:" + "x" * 128
    capsys.readouterr()


@pytest.mark.parametrize("verbosity", [0, 2])
def test_success_with_no_output(child, tmp_path, monkeypatch, verbosity, capsys):
    monkeypatch.setenv("VELES_TEST_CHILD_MODE", "quiet")
    result = run_make(str(child), tmp_path / "unused.mk", tmp_path, verbosity)
    assert result.returncode == 0
    assert result.output == ""
    capsys.readouterr()


@pytest.mark.parametrize("verbosity", [0, 2])
def test_missing_executable_surfaces_os_error(tmp_path, verbosity):
    with pytest.raises(FileNotFoundError):
        run_make(
            str(tmp_path / "nonexistent"), tmp_path / "unused.mk", tmp_path, verbosity
        )


@pytest.mark.parametrize("jobs", [0, -1])
def test_invalid_job_count_never_launches_process(tmp_path, monkeypatch, jobs):
    def forbidden(*args, **kwargs):
        pytest.fail("invalid job count must fail before launching a process")

    monkeypatch.setattr("buildtools.runner.subprocess.run", forbidden)
    monkeypatch.setattr("buildtools.runner.subprocess.Popen", forbidden)
    with pytest.raises(ValueError, match="at least 1"):
        run_make("unused", tmp_path / "unused.mk", tmp_path, 0, jobs=jobs)
