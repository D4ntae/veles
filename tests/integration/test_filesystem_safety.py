"""Exercise filesystem policy across fresh interpreters using only text files."""

import subprocess
import sys
from pathlib import Path

import pytest


# Override every policy root before invoking filesystem operations in the child.
# No CLI, plugin, provider, compiler, or executable artifact is involved.
CHILD = """
import sys
from pathlib import Path
from buildtools import clean
from buildtools.publication import publish_files

root = Path(sys.argv[1])
clean.ROOT = root
clean.CACHE_DIR = root / 'cache'
clean.DIST_DIR = root / 'dist'
Path.home = classmethod(lambda cls: root / 'home')
operation = sys.argv[2]
target = root / 'custom'
try:
    if operation == 'prepare':
        clean.prepare_build_directory(target)
    elif operation == 'publish':
        publish_files(target, [(root / 'source.txt', Path('published.txt'))])
    elif operation == 'clean':
        clean.clean_build_directory(target)
    else:
        raise ValueError('unknown test operation')
except ValueError as error:
    print(str(error), file=sys.stderr)
    sys.exit(2)
"""


def run_operation(root, operation):
    return subprocess.run(
        [sys.executable, "-c", CHILD, str(root), operation],
        cwd=Path(__file__).resolve().parents[2],
        capture_output=True,
        text=True,
        timeout=10,
    )


def test_ownership_survives_process_restart(tmp_path):
    root = tmp_path / "repository"
    root.mkdir()
    (root / "source.txt").write_text("harmless text")
    for operation in ("prepare", "publish", "clean"):
        result = run_operation(root, operation)
        assert result.returncode == 0, result.stderr
        if operation == "publish":
            assert (root / "custom" / "published.txt").read_text() == "harmless text"
    assert not (root / "custom").exists()
    assert (root / "source.txt").read_text() == "harmless text"


@pytest.mark.parametrize("operation", ["prepare", "publish", "clean"])
def test_fresh_process_refuses_unowned_files(tmp_path, operation):
    root = tmp_path / "repository"
    target = root / "custom"
    target.mkdir(parents=True)
    sentinel = target / "keep.txt"
    sentinel.write_text("irreplaceable")
    (root / "source.txt").write_text("new text")
    result = run_operation(root, operation)
    assert result.returncode == 2
    assert "unowned" in result.stderr
    assert sentinel.read_text() == "irreplaceable"
    assert {path.name for path in target.iterdir()} == {"keep.txt"}
