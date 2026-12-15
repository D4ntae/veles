from pathlib import Path

MIN_PYTHON_VERSION = (3, 11)

ROOT = Path(__file__).parent.parent
CONFIG_TOML = ROOT / "build.toml"
CACHE_DIR = ROOT / "cache"
DIST_DIR = ROOT / "dist"
