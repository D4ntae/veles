from __future__ import annotations

import argparse
from pathlib import Path

from buildtools import ROOT
from buildtools.commands.base import Command
from buildtools.errors import VelesError
from buildtools.plugins.api import PAYLOAD_TYPES
from buildtools.plugins.catalog import PLUGIN_CATEGORIES, PluginCatalog
from buildtools.plugins.scaffold import ScaffoldResult, scaffold_plugin
from buildtools.plugins.validation import (
    PluginValidation,
    validate_package,
    validate_plugin_id,
    validate_with_config,
)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="veles.py plugin",
        description="List, scaffold, and validate bundled plugin packages.",
    )
    commands = parser.add_subparsers(dest="plugin_command", required=True)

    list_parser = commands.add_parser("list", help="list bundled plugin packages")
    list_parser.add_argument("--category", choices=PLUGIN_CATEGORIES)

    new_parser = commands.add_parser("new", help="create a plugin package")
    new_parser.add_argument("category", choices=PLUGIN_CATEGORIES)
    new_parser.add_argument("name")
    new_parser.add_argument("--display-name")
    new_parser.add_argument(
        "--core-output",
        choices=("exe", "dll", "shellcode"),
        help="core artifact produced by an output plugin",
    )
    new_parser.add_argument(
        "--payload-type",
        action="append",
        choices=PAYLOAD_TYPES,
        dest="payload_types",
        help="payload type accepted by a processor plugin; may be repeated",
    )
    new_parser.add_argument(
        "--dry-run",
        action="store_true",
        help="show generated paths without writing files",
    )

    validate_parser = commands.add_parser(
        "validate", help="validate a plugin package or resolved plan"
    )
    validate_parser.add_argument("plugin_id", nargs="?")
    validate_parser.add_argument(
        "--all", action="store_true", help="validate every bundled package"
    )
    validate_parser.add_argument(
        "--config",
        type=Path,
        help="also validate the plugin's resolved plan in this profile",
    )
    return parser


def _display_path(path: Path) -> Path:
    try:
        return path.relative_to(ROOT)
    except ValueError:
        return path


def _list_plugins(category: str | None) -> int:
    catalog = PluginCatalog.discover()
    packages = [
        package
        for package in catalog.plugins.values()
        if category is None or package.category == category
    ]
    print(f"{'Plugin':<34} {'Kind':<14} Name")
    for package in packages:
        kind = "Full" if (package.path / "plugin.py").is_file() else "C-only"
        print(f"{package.plugin_id:<34} {kind:<14} {package.name}")
    return 0


def _print_scaffold(result: ScaffoldResult) -> None:
    action = "Would create" if result.dry_run else "Created"
    print(f"{action} {_display_path(result.path)}")
    for path in result.files:
        print(f"  {_display_path(path)}")
    print("\nSelect it with:\n")
    print(result.selection)
    print("\nThen run:")
    print(f"  python veles.py plugin validate {result.plugin_id}")
    print(f"  python veles.py plugin validate {result.plugin_id} --config build.toml")


def _new_plugin(args: argparse.Namespace) -> int:
    result = scaffold_plugin(
        args.category,
        args.name,
        display_name=args.display_name,
        core_output=args.core_output,
        payload_types=tuple(args.payload_types or ()),
        dry_run=args.dry_run,
    )
    if not result.dry_run:
        validate_plugin_id(result.plugin_id)
    _print_scaffold(result)
    return 0


def _print_validation(validation: PluginValidation) -> None:
    print(f"Validating {validation.plugin_id}")
    for check in validation.checks:
        suffix = f": {check.detail}" if check.detail else ""
        print(f"  ok  {check.name}{suffix}")
    print("\nPlugin validation passed.")


def _validate_plugins(args: argparse.Namespace) -> int:
    if args.all and args.plugin_id:
        raise VelesError("provide a plugin id or --all, not both")
    if not args.all and not args.plugin_id:
        raise VelesError("plugin validate requires a plugin id or --all")
    if args.all and args.config is not None:
        raise VelesError("--config cannot be combined with --all")

    if args.all:
        catalog = PluginCatalog.discover()
        validations = [
            validate_package(package) for package in catalog.plugins.values()
        ]
    elif args.config is not None:
        validations = [validate_with_config(args.plugin_id, args.config)]
    else:
        validations = [validate_plugin_id(args.plugin_id)]

    for index, validation in enumerate(validations):
        if index:
            print()
        _print_validation(validation)
    return 0


def run(argv: list[str]) -> int:
    args = _parser().parse_args(argv)
    if args.plugin_command == "list":
        return _list_plugins(args.category)
    if args.plugin_command == "new":
        return _new_plugin(args)
    if args.plugin_command == "validate":
        return _validate_plugins(args)
    raise RuntimeError(f"unknown plugin command: {args.plugin_command}")


COMMAND = Command("plugin", "list, scaffold, and validate plugin packages", run)
