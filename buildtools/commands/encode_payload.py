from __future__ import annotations

import argparse
from pathlib import Path

from build_options import CORE_SCHEMA
from buildtools import CACHE_DIR, ROOT
from buildtools.commands.base import Command
from buildtools.config import load_toml, resolve_config, validate_bootstrap
from buildtools.errors import VelesError
from buildtools.plugins import PluginCatalog, PluginRegistry


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="veles.py encode-payload",
        description="Encode an external payload with selected pipeline stages.",
    )
    parser.add_argument("input", nargs="?")
    parser.add_argument("-o", "--output")
    parser.add_argument("--config", type=Path, default=ROOT / "build.toml")
    parser.add_argument("--stages")
    parser.add_argument("-v", "--verbose", action="count", default=0)
    return parser


def run(argv: list[str]) -> int:
    args = _parser().parse_args(argv)
    config_path = args.config if args.config.is_absolute() else ROOT / args.config
    config_path = config_path.resolve()
    toml_cfg = load_toml(config_path)
    validate_bootstrap(toml_cfg)
    catalog = PluginCatalog.discover()
    registry = PluginRegistry.select(toml_cfg, catalog)
    schema = registry.combined_schema(CORE_SCHEMA)
    config = resolve_config(toml_cfg, schema, {})
    registry.configure(config)

    selected_stages = list(toml_cfg.get("plugins", {}).get("pipeline", []))
    stages = (
        [stage.strip() for stage in args.stages.split(",") if stage.strip()]
        if args.stages is not None
        else selected_stages
    )
    missing = [stage for stage in stages if stage not in selected_stages]
    if missing:
        raise VelesError(
            "stages are not selected in the build configuration: " + ", ".join(missing)
        )

    input_path = Path(args.input) if args.input else config.get("payload.path", Path)
    if input_path is None:
        raise VelesError("input path is required")
    if not input_path.is_absolute():
        input_path = ROOT / input_path
    if not input_path.is_file():
        raise VelesError(f"input payload does not exist: {input_path}")

    pipeline = registry.prepare_external_pipeline(config, tuple(stages))
    data = input_path.read_bytes()
    encoded = pipeline.encode_pipeline(data)
    output = (
        Path(args.output)
        if args.output
        else CACHE_DIR / f"{input_path.stem}.encoded{input_path.suffix or '.bin'}"
    )
    if not output.is_absolute():
        output = ROOT / output
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_bytes(encoded)
    print(f"encoded payload: {len(data)} -> {len(encoded)} bytes ({output})")
    return 0


COMMAND = Command(
    "encode-payload",
    "encode an external payload with the configured pipeline",
    run,
)
