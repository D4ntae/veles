from __future__ import annotations

from buildtools.build import (
    prepare_build,
    write_config_headers,
    write_encrypted_instance,
    write_generated_build_metadata,
)
from buildtools.commands.base import Command
from buildtools.lsp import write_compile_commands, write_compile_flags


def run(argv: list[str]) -> int:
    build = prepare_build(argv, "veles.py add-lsp")
    artifact = build.registry.prepare_artifact(build.config)
    write_config_headers(build, artifact)
    write_encrypted_instance(build, artifact)
    write_generated_build_metadata(build)
    write_compile_flags(build.native, build.verbosity)
    write_compile_commands(build.native, build.verbosity)
    return 0


COMMAND = Command(
    "add-lsp",
    "generate clangd files and included configs without building",
    run,
)
