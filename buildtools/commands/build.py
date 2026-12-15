from __future__ import annotations

from pathlib import Path
from types import MappingProxyType

from buildtools import ROOT
from buildtools.build import (
    ResolvedBuild,
    prepare_build,
    write_config_headers,
    write_encrypted_instance,
    write_generated_build_metadata,
)
from buildtools.commands.base import Command
from buildtools.commands.doctor import print_doctor_status
from buildtools.config import print_config
from buildtools.core import TransformContext
from buildtools.errors import VelesError
from buildtools.native import write_native_makefile
from buildtools.publication import publish_files
from buildtools.runner import run_make
from buildtools.tools import check_xwin, print_prerequisite_hints


def print_build_summary(build: ResolvedBuild) -> None:
    print_config(
        build.config, build.registry, build.output_plan, color=build.color_output
    )
    passes = " -> ".join(build.llvm_passes) if build.llvm_passes else "(none)"
    print(f"  llvm passes: {passes}\n")


def _publish_outputs(build: ResolvedBuild, artifact: Path) -> tuple[Path, ...]:
    plan = build.output_plan
    artifact_name = plan.artifact_name or artifact.name
    publications = (
        (artifact, Path(artifact_name)),
        *((item.source, item.destination) for item in plan.companion_files),
    )
    try:
        return publish_files(build.dist_dir, publications)
    except (OSError, ValueError) as exc:
        raise VelesError(f"could not publish build outputs: {exc}") from exc


def compile_and_publish(build: ResolvedBuild) -> None:
    mode = build.config.get("build.mode", str)
    if build.verbosity < 2:
        print(
            f"Compiling ({mode}, {build.native_core.format} intermediate "
            f"for {build.core.format})..."
        )
    result = run_make(
        build.native.make,
        build.native.makefile,
        build.native.root,
        build.verbosity,
        build.jobs,
    )
    if result.returncode != 0:
        raise VelesError("build failed", result.returncode)

    artifact = build.core_artifact
    transform_tools = MappingProxyType(
        {
            name: str(build.tools[name].path)
            for transform in build.output_plan.transforms
            for name in transform.required_tools
        }
    )
    transform_context = TransformContext(
        config=build.config,
        build_dir=build.build_dir,
        tools=transform_tools,
        verbosity=build.verbosity,
    )
    for transform in build.output_plan.transforms:
        try:
            artifact = transform.run(transform_context, artifact)
        except VelesError as exc:
            raise VelesError(
                f"artifact transform {transform.name} failed: {exc}", exc.exit_code
            ) from exc
        resolved = artifact.resolve()
        if not resolved.is_file():
            raise VelesError(
                f"artifact transform {transform.name} reported a missing artifact: "
                f"{artifact}"
            )
        if not resolved.is_relative_to(build.build_dir.resolve()):
            raise VelesError(
                f"artifact transform {transform.name} escaped the build directory: "
                f"{artifact}"
            )

    outputs = _publish_outputs(build, artifact)
    if build.verbosity >= 1:
        for output in outputs:
            try:
                label = output.relative_to(ROOT)
            except ValueError:
                label = output
            print(f"output: {label}")
    print("Build succeeded.")


def build_artifact(build: ResolvedBuild) -> int:
    if any(not info.ok for info in build.tools.values()) or any(
        not item["ok"] for item in check_xwin()
    ):
        print_doctor_status(build.tools, color=build.color_output)
        print_prerequisite_hints()
        return 1

    if build.verbosity >= 1:
        print_build_summary(build)

    artifact = build.registry.prepare_artifact(build.config)
    write_config_headers(build, artifact)
    write_encrypted_instance(build, artifact)
    write_generated_build_metadata(build)
    write_native_makefile(build.native, build.verbosity)
    tool_paths = MappingProxyType(
        {
            name: str(info.path)
            for name, info in build.tools.items()
            if info.ok and info.path is not None
        }
    )
    build.registry.run_generators(
        build.config,
        artifact,
        tool_paths,
        build.verbosity,
    )

    build.build_dir.mkdir(parents=True, exist_ok=True)
    compile_and_publish(build)
    return 0


def run(argv: list[str]) -> int:
    return build_artifact(prepare_build(argv, "veles.py build", allow_clean=True))


COMMAND = Command("build", "build the configured artifact", run, default=True)
