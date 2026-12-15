from pathlib import Path

import pytest

from buildtools import clean


@pytest.fixture
def output_sandbox(tmp_path, monkeypatch):
    """Redirect output policy roots; destructive tests never use real outputs."""
    root = tmp_path / "repository"
    root.mkdir()
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setattr(clean, "ROOT", root)
    monkeypatch.setattr(clean, "CACHE_DIR", root / "cache")
    monkeypatch.setattr(clean, "DIST_DIR", root / "dist")
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: home))
    return root
