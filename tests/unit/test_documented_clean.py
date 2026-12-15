"""cli/development-commands.md: clean needs no profile and supports custom paths."""

import pytest

from buildtools import config
from buildtools.clean import ownership_marker, prepare_build_directory
from buildtools.commands import clean as command
from buildtools.errors import VelesError


@pytest.fixture
def clean_command(output_sandbox, monkeypatch):
    monkeypatch.setattr(command, "CACHE_DIR", output_sandbox / "cache")
    monkeypatch.setattr(command, "DIST_DIR", output_sandbox / "dist")

    def forbidden_profile_load(*args, **kwargs):
        pytest.fail("clean must not load a profile")

    monkeypatch.setattr(config, "load_toml", forbidden_profile_load)
    return output_sandbox


def test_default_clean_without_any_profile(clean_command, capsys):
    root = clean_command
    for name in ("cache", "dist"):
        path = root / name
        path.mkdir()
        (path / "old.txt").write_text("old")
    assert not (root / "build.toml").exists()
    assert command.run([]) == 0
    assert not (root / "cache").exists()
    assert not (root / "dist").exists()
    assert capsys.readouterr().out.count("removed:") == 2
    assert command.run([]) == 0
    assert capsys.readouterr().out.count("already clean:") == 2


@pytest.mark.parametrize("flag", ["--cache-dir", "--build-dir"])
def test_custom_paths_are_honored(clean_command, flag):
    root = clean_command
    cache = prepare_build_directory(root / ".work" / "cache")
    dist = prepare_build_directory(root / ".work" / "dist")
    for path in (cache, dist):
        (path / "old.txt").write_text("old")
    assert command.run([flag, str(cache), "--dist-dir", str(dist)]) == 0
    for path in (cache, dist):
        assert not path.exists()
        assert not ownership_marker(path).exists()


def test_invalid_second_target_does_not_delete_first(clean_command):
    """Safety boundary: validate all paths before beginning deletion."""
    root = clean_command
    cache = prepare_build_directory(root / "owned")
    (cache / "keep.txt").write_text("keep cache")
    dist = root / "unowned"
    dist.mkdir()
    (dist / "keep.txt").write_text("keep distribution")
    with pytest.raises(VelesError, match="unowned"):
        command.run(["--cache-dir", str(cache), "--dist-dir", str(dist)])
    assert (cache / "keep.txt").read_text() == "keep cache"
    assert (dist / "keep.txt").read_text() == "keep distribution"
