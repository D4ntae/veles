from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from buildtools import ROOT
from buildtools.console import BOLD, RESET
from buildtools.core.api import ArtifactTransform, TransformContext
from buildtools.errors import VelesError
from buildtools.redaction import SecretRedactor
from buildtools.schema import (
    Condition,
    ConfigConstraint,
    ConfigField,
    ConfigSchema,
    FieldUI,
    ResolvedConfig,
)


def _run(
    command: list[str],
    ctx: TransformContext,
    label: str,
    *,
    cwd: Path = ROOT,
    secrets: tuple[str, ...] = (),
) -> None:
    redactor = SecretRedactor(
        (
            *secrets,
            *(
                str(ctx.config.values[field.key])
                for field in ctx.config.schema.fields
                if field.secret and ctx.config.values.get(field.key) is not None
            ),
        )
    )
    if ctx.verbosity >= 2:
        print(f"{BOLD}{label}:{RESET} {redactor.redact(' '.join(command))}")
    # Capture both streams: children may echo their arguments even on failure.
    result = subprocess.run(command, cwd=cwd, capture_output=True, text=True)
    if ctx.verbosity >= 2 or result.returncode != 0:
        if result.stdout:
            print(redactor.redact(result.stdout), end="")
        if result.stderr:
            print(redactor.redact(result.stderr), end="", file=sys.stderr)
    if result.returncode == 0:
        return
    raise VelesError(
        f"{label} failed with status {result.returncode}", result.returncode
    )


def pe_signing_schema(prefix: str) -> ConfigSchema:
    enabled = f"{prefix}.enabled"
    domain = f"{prefix}.domain"
    pfx = f"{prefix}.pfx"
    password = f"{prefix}.password"
    return ConfigSchema(
        (
            ConfigField(
                key=enabled,
                value_type=bool,
                description="Sign the PE artifact before output packaging",
                default=False,
                ui=FieldUI(label="Sign PE artifact"),
            ),
            ConfigField(
                key=domain,
                value_type=str,
                description="Domain used for generated certificate metadata",
                default=None,
                ui=FieldUI(
                    label="Certificate domain",
                    placeholder="Used to generate certificate metadata",
                    visible_when=Condition(enabled, "equals", True),
                ),
            ),
            ConfigField(
                key=pfx,
                value_type=Path,
                description="Existing PFX certificate",
                default=None,
                ui=FieldUI(
                    label="PFX certificate",
                    accept=".pfx,.p12",
                    visible_when=Condition(enabled, "equals", True),
                ),
            ),
            ConfigField(
                key=password,
                value_type=str,
                description="PFX password",
                default=None,
                secret=True,
                ui=FieldUI(
                    label="PFX password",
                    visible_when=Condition(enabled, "equals", True),
                ),
            ),
        ),
        constraints=(
            ConfigConstraint(
                kind="any-of",
                paths=(domain, pfx),
                message="Provide a certificate domain or a PFX certificate.",
                error_path=prefix,
                when=Condition(enabled, "equals", True),
            ),
        ),
    )


def _sign_pe(ctx: TransformContext, artifact: Path, prefix: str) -> Path:
    domain = ctx.config.get(f"{prefix}.domain", str)
    certificate = ctx.config.get(f"{prefix}.pfx", Path)
    password = ctx.config.get(f"{prefix}.password", str, "")
    signed = ctx.build_dir / "transforms" / "signing" / artifact.name
    signed.parent.mkdir(parents=True, exist_ok=True)
    command = [
        sys.executable,
        str(ROOT / "tools" / "limelighter.py"),
        "-I",
        str(artifact),
        "-O",
        str(signed),
    ]
    if domain:
        command.extend(("-Domain", domain))
    else:
        command.extend(("-Real", str(certificate)))
        if password:
            command.extend(("-Password", password))
    _run(command, ctx, "signing", secrets=(password,))
    return signed


def configured_pe_signing_transforms(
    config: ResolvedConfig,
    prefix: str,
) -> tuple[ArtifactTransform, ...]:
    """Return the PE-signing transform configured by one output plugin."""
    if not config.get(f"{prefix}.enabled", bool):
        return ()
    domain = config.get(f"{prefix}.domain", str)
    certificate = config.get(f"{prefix}.pfx", Path)
    if not domain and certificate is None:
        raise VelesError(f"{prefix}.enabled requires {prefix}.domain or {prefix}.pfx")
    if certificate is not None:
        path = certificate if certificate.is_absolute() else ROOT / certificate
        if not path.is_file():
            raise VelesError(f"{prefix}.pfx does not exist: {path}")

    def sign(ctx: TransformContext, artifact: Path) -> Path:
        return _sign_pe(ctx, artifact, prefix)

    return (ArtifactTransform("sign-pe", sign, ("openssl", "osslsigncode")),)


def _remove_pe_header_magic(path: Path) -> None:
    data = bytearray(path.read_bytes())
    if len(data) < 0x40 or data[:2] != b"MZ":
        raise VelesError(f"cannot remove header magic from invalid PE: {path}")

    pe_offset = int.from_bytes(data[0x3C:0x40], "little")
    if pe_offset > len(data) - 4 or data[pe_offset : pe_offset + 4] != b"PE\0\0":
        raise VelesError(f"cannot remove header magic from invalid PE: {path}")

    data[:2] = b"\0\0"
    data[pe_offset : pe_offset + 4] = b"\0\0\0\0"
    path.write_bytes(data)


def remove_pe_header_magic_transform() -> ArtifactTransform:
    def transform(ctx: TransformContext, artifact: Path) -> Path:
        output = ctx.build_dir / "transforms" / "pe-header-magic" / artifact.name
        output.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(artifact, output)
        _remove_pe_header_magic(output)
        return output

    return ArtifactTransform(
        "remove-pe-header-magic",
        transform,
        conflicts_with=frozenset({"sign-pe"}),
    )


def zip_archive_transform(
    source_directory: Path,
    artifact_destination: Path,
    filename: str,
    *,
    password: str = "",
    excluded_paths: tuple[Path, ...] = (),
) -> ArtifactTransform:
    source_directory = source_directory.resolve()
    artifact_destination = Path(artifact_destination)
    if (
        artifact_destination.is_absolute()
        or not artifact_destination.parts
        or ".." in artifact_destination.parts
        or artifact_destination.name in {"", ".", ".."}
    ):
        raise VelesError("ZIP artifact destination must be a relative file path")
    if Path(filename).name != filename or Path(filename).suffix.lower() != ".zip":
        raise VelesError("ZIP artifact name must be a .zip filename")

    exclusions = tuple(Path(path) for path in excluded_paths)
    if any(
        path.is_absolute()
        or not path.parts
        or ".." in path.parts
        or path.name in {"", ".", ".."}
        for path in exclusions
    ):
        raise VelesError("ZIP excluded paths must be relative paths")

    def transform(ctx: TransformContext, artifact: Path) -> Path:
        if not source_directory.is_dir():
            raise VelesError(f"ZIP source directory does not exist: {source_directory}")
        output = ctx.build_dir / filename
        output.unlink(missing_ok=True)

        with tempfile.TemporaryDirectory(prefix="veles-archive-") as temporary:
            staging_root = Path(temporary)
            staged_directory = staging_root / source_directory.name
            shutil.copytree(source_directory, staged_directory)
            for excluded_path in exclusions:
                excluded = staged_directory / excluded_path
                if excluded.is_dir():
                    shutil.rmtree(excluded)
                else:
                    excluded.unlink(missing_ok=True)
            staged_artifact = staged_directory / artifact_destination
            staged_artifact.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(artifact, staged_artifact)

            command = [
                ctx.tools["7z"],
                "a",
                "-tzip",
                "-y",
                str(output),
                staged_directory.name,
            ]
            if password:
                command.extend((f"-p{password}", "-mem=AES256"))
            _run(
                command,
                ctx,
                "ZIP archive creation",
                cwd=staging_root,
                secrets=(password,),
            )

        if not output.is_file():
            raise VelesError(f"7z did not create the expected archive: {output}")
        return output

    return ArtifactTransform("zip-archive", transform, ("7z",))
