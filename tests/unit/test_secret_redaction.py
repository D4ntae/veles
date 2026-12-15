import os
import subprocess
import sys
from pathlib import Path

import pytest

from buildtools.core.api import TransformContext
from buildtools.core.transforms import _run
from buildtools.errors import VelesError
from buildtools.redaction import SecretRedactor
from buildtools.schema import ConfigField, ConfigSchema, ResolvedConfig


@pytest.mark.parametrize("chunk_size", [1, 2, 3, 7, 64])
@pytest.mark.parametrize(
    "secrets", [("password",), ("pass", "password"), ("a\nb",), ()]
)
def test_stream_redaction_handles_every_boundary(chunk_size, secrets):
    text = "before password / a\nb / password after"
    redactor = SecretRedactor(secrets)
    output = "".join(
        redactor.feed(text[index : index + chunk_size])
        for index in range(0, len(text), chunk_size)
    )
    output += redactor.feed("", final=True)
    assert output == SecretRedactor(secrets).redact(text)


def test_redaction_is_literal_and_does_not_reprocess_replacements():
    redactor = SecretRedactor(("[p.*]", "redacted", ""))
    assert redactor.redact("[p.*] redacted public") == "(redacted) (redacted) public"


@pytest.mark.parametrize("verbosity", [0, 2])
@pytest.mark.parametrize("exit_code", [0, 1])
def test_transform_redacts_commands_and_both_child_streams(
    tmp_path, capsys, verbosity, exit_code
):
    secret = "private-certificate-password"
    schema = ConfigSchema((ConfigField("test.password", str, "Password", secret=True),))
    config = ResolvedConfig({"test.password": secret}, {}, schema)
    ctx = TransformContext(config, tmp_path, {}, verbosity)
    command = [
        sys.executable,
        "-c",
        "import sys; print(sys.argv[1]); print(sys.argv[1], file=sys.stderr); "
        "sys.exit(int(sys.argv[2]))",
        secret,
        str(exit_code),
    ]
    if exit_code:
        with pytest.raises(VelesError, match="failed with status"):
            _run(command, ctx, "test", cwd=tmp_path)
    else:
        _run(command, ctx, "test", cwd=tmp_path)
    captured = capsys.readouterr()
    assert secret not in captured.out + captured.err
    if verbosity == 2 or exit_code:
        assert "(redacted)" in captured.out
        assert "(redacted)" in captured.err
    else:
        assert captured.out == captured.err == ""


def test_explicit_transform_secret_is_redacted(tmp_path, monkeypatch, capsys):
    ctx = TransformContext(ResolvedConfig({}, {}, ConfigSchema(())), tmp_path, {}, 2)
    secret = "archive-password"
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda *args, **kwargs: subprocess.CompletedProcess(
            args[0], 0, stdout=secret, stderr=secret
        ),
    )
    _run(["unused", f"-p{secret}"], ctx, "archive", secrets=(secret,))
    captured = capsys.readouterr()
    assert secret not in captured.out + captured.err
    assert "-p(redacted)" in captured.out


def test_build_children_do_not_inherit_bootstrap_password(monkeypatch):
    from deployment.app.security import build_environment

    monkeypatch.setenv("VELES_INITIAL_PASSWORD", "bootstrap-only")
    monkeypatch.setenv("XWIN_DIR", "/opt/xwin")
    environment = build_environment()
    assert "VELES_INITIAL_PASSWORD" not in environment
    assert environment["XWIN_DIR"] == "/opt/xwin"
    assert os.environ["VELES_INITIAL_PASSWORD"] == "bootstrap-only"


def test_service_keeps_verbose_build_flag():
    # No service dependencies or build execution needed for this contract.
    source = (Path(__file__).parents[2] / "deployment/app/builder.py").read_text()
    assert '"-vv"' in source
