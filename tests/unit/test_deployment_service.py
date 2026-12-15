import asyncio
import io
import uuid
from pathlib import Path
from types import SimpleNamespace

from fastapi import HTTPException, UploadFile
import pytest

from deployment.app.auth import (
    authenticated_user,
    hash_password,
    token_digest,
    utc_expiry,
)
from deployment.app.builder import BuildWorker
from deployment.app.database import Database
from deployment.app.main import _normalize_managed_paths, create_artifact
from deployment.app.resources import QueueFull, ResourceBudget, append_log
from deployment.app.settings import Settings


def _settings(tmp_path: Path, **overrides) -> Settings:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    (workspace / "veles.py").touch()
    values = {
        "data_dir": tmp_path / "data",
        "preset_dir": tmp_path / "presets",
        "payload_dir": tmp_path / "payloads",
        "build_workspace": workspace,
        "build_timeout": 30.0,
        "poll_interval": 0.1,
        "initial_username": "veles",
        "initial_password": None,
        "token_ttl_hours": 12,
    }
    values.update(overrides)
    return Settings(**values)


def test_settings_prepare_creates_private_service_directories(tmp_path):
    settings = _settings(tmp_path)

    settings.prepare()

    for directory in (settings.data_dir, settings.artifacts_dir, settings.log_dir):
        assert directory.is_dir()
        assert directory.stat().st_mode & 0o777 == 0o700


@pytest.mark.parametrize(
    ("override", "message"),
    [
        ({"build_timeout": 0}, "build timeout"),
        ({"build_timeout": float("nan")}, "finite"),
        ({"poll_interval": float("inf")}, "finite"),
        ({"token_ttl_hours": 0}, "token TTL"),
        ({"max_upload_bytes": 129, "max_request_bytes": 128}, "max_upload_bytes"),
    ],
)
def test_settings_reject_invalid_resource_configuration(tmp_path, override, message):
    settings = _settings(tmp_path, **override)

    with pytest.raises(ValueError, match=message):
        settings.prepare()


def test_database_auth_tokens_queue_and_restart_recovery(tmp_path):
    async def check():
        database = Database(tmp_path / "service.sqlite")
        assert await database.initialize() == []

        password_hash = hash_password("correct horse battery staple")
        assert await database.ensure_initial_user("veles", password_hash)
        user = await database.get_user("veles")
        token = "test-token"
        digest = token_digest(token)
        await database.create_token(digest, user["id"], utc_expiry(1))
        assert (await database.get_user_for_token(digest))["username"] == "veles"

        await database.change_password(
            user["id"], hash_password("replacement password value")
        )
        assert await database.get_user_for_token(digest) is None

        await database.insert_build("first", "upload", None, "raw", max_pending=1)
        with pytest.raises(QueueFull):
            await database.insert_build("second", "upload", None, "raw", max_pending=1)

        claimed = await database.claim_oldest()
        assert claimed["id"] == "first"
        assert claimed["status"] == "building"
        assert await database.initialize() == ["first"]
        assert (await database.get_build("first"))["status"] == "queued"
        assert await database.cancel("first")
        assert (await database.get_build("first"))["status"] == "cancelled"

    asyncio.run(check())


def test_malformed_non_ascii_bearer_token_returns_unauthorized():
    class MissingTokenDatabase:
        async def get_user_for_token(self, digest):
            assert digest == token_digest("påssword")
            return None

    request = SimpleNamespace(
        headers={"Authorization": "Bearer påssword"},
        app=SimpleNamespace(state=SimpleNamespace(database=MissingTokenDatabase())),
    )

    with pytest.raises(HTTPException) as error:
        asyncio.run(authenticated_user(request))
    assert error.value.status_code == 401


def test_recovered_job_ids_cannot_escape_the_artifact_directory(tmp_path):
    settings = _settings(tmp_path)
    settings.prepare()
    worker = BuildWorker(settings, database=None)
    valid_id = str(uuid.uuid4())

    worker.mark_interrupted_logs(["../escape", valid_id])

    assert not (settings.data_dir / "escape" / "build.log").exists()
    assert (settings.artifacts_dir / valid_id / "build.log").is_file()


def test_managed_paths_reject_host_files_and_normalize_payloads(tmp_path):
    request_dir = tmp_path / "artifacts" / str(uuid.uuid4())
    inputs = request_dir / "inputs"
    inputs.mkdir(parents=True)
    attachment = inputs / "wrapper.ps1"
    attachment.write_text("wrapper")
    payload = request_dir / "payload.bin"
    payload.write_bytes(b"payload")
    profile = {
        "plugins": {"delivery": "resource", "output": "powershell"},
        "output": {"powershell": {"template": str(attachment.resolve())}},
    }

    _normalize_managed_paths(profile, request_dir, payload)

    assert profile["payload"]["path"] == str(payload.resolve())

    profile["output"]["powershell"]["template"] = "/etc/passwd"
    with pytest.raises(HTTPException, match="file upload"):
        _normalize_managed_paths(profile, request_dir, payload)


def test_managed_paths_reject_profile_payload_paths(tmp_path):
    request_dir = tmp_path / "artifacts" / str(uuid.uuid4())
    request_dir.mkdir(parents=True)
    profile = {
        "plugins": {"delivery": "pdf"},
        "payload": {"path": "/data/builds.db"},
    }

    with pytest.raises(HTTPException, match="upload or payload reference"):
        _normalize_managed_paths(profile, request_dir, None)


def test_artifact_submission_cannot_read_arbitrary_service_files(tmp_path, monkeypatch):
    async def check():
        settings = _settings(tmp_path)
        settings.prepare()
        database = Database(settings.database_path)
        await database.initialize()
        resources = ResourceBudget(settings)
        request = SimpleNamespace(
            app=SimpleNamespace(
                state=SimpleNamespace(
                    settings=settings,
                    database=database,
                    resources=resources,
                )
            )
        )

        async def unexpected_preflight(*args, **kwargs):
            raise AssertionError("unsafe profile reached preflight")

        monkeypatch.setattr(
            "deployment.app.main._preflight_profile", unexpected_preflight
        )
        profile = UploadFile(
            io.BytesIO(
                b'[plugins]\ndelivery = "pdf"\n\n'
                b'[payload]\nformat = "exe"\npath = "/etc/passwd"\n'
            ),
            filename="malicious.toml",
        )

        with pytest.raises(HTTPException, match="upload or payload reference"):
            await create_artifact(
                request,
                payload=None,
                payload_reference=None,
                profile=profile,
                preset=None,
                configuration=None,
                attachments=None,
                attachment_fields=None,
            )
        assert list(settings.artifacts_dir.iterdir()) == []

    asyncio.run(check())


def test_build_outputs_reject_symbolic_links(tmp_path):
    dist = tmp_path / "dist"
    dist.mkdir()
    output = dist / "payload.bin"
    output.write_bytes(b"output")
    assert BuildWorker._regular_outputs(dist) == [output]

    (dist / "alias.bin").symlink_to(output)
    with pytest.raises(ValueError, match="symbolic link"):
        BuildWorker._regular_outputs(dist)


def test_append_log_enforces_limit_and_marks_truncation():
    log = io.BytesIO()
    append_log(log, b"A" * 100, 64)

    content = log.getvalue()
    assert len(content) == 64
    assert content.endswith(b"\n--- Log truncated at configured byte limit ---\n")

    append_log(log, b"ignored", 64)
    assert log.getvalue() == content
