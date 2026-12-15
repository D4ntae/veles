"""start-here/installation.md and cli/doctor.md: xwin SDK/CRT layout checks.

No real SDK or native toolchain is used, and no executable is invoked.
"""

from pathlib import Path

from buildtools import tools


# Independent of the implementation's list: installation promises SDK + CRT.
REQUIRED_DIRECTORIES = (
    "crt/include",
    "sdk/include/um",
    "sdk/include/shared",
    "sdk/include/ucrt",
    "crt/lib/x86_64",
    "sdk/lib/um/x86_64",
    "sdk/lib/ucrt/x86_64",
)


def make_layout(root):
    for relative in REQUIRED_DIRECTORIES:
        (root / relative).mkdir(parents=True)


def test_default_xwin_location_uses_home(output_sandbox, monkeypatch):
    monkeypatch.delenv("XWIN_DIR", raising=False)
    root = Path.home() / ".xwin-cache" / "splat"
    make_layout(root)
    assert tools.xwin_dir() == root
    results = tools.check_xwin()
    assert {row["path"] for row in results} == {
        root / relative for relative in REQUIRED_DIRECTORIES
    }
    assert all(row["ok"] for row in results)


def test_xwin_dir_environment_override(tmp_path, monkeypatch):
    root = tmp_path / "custom-sdk"
    make_layout(root)
    monkeypatch.setenv("XWIN_DIR", str(root))
    assert tools.xwin_dir() == root
    assert all(row["ok"] for row in tools.check_xwin())


def test_missing_layout_is_reported(tmp_path, monkeypatch):
    root = tmp_path / "missing-sdk"
    monkeypatch.setenv("XWIN_DIR", str(root))
    results = tools.check_xwin()
    assert results
    assert all(not row["ok"] for row in results)
    assert not root.exists()


def test_files_are_not_a_valid_sdk_directory_layout(tmp_path, monkeypatch):
    root = tmp_path / "invalid-sdk"
    for relative in REQUIRED_DIRECTORIES:
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("not a directory")
    monkeypatch.setenv("XWIN_DIR", str(root))
    results = tools.check_xwin()
    assert all(not row["ok"] for row in results)
