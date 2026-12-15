from __future__ import annotations

import asyncio
import codecs
import json
import re
import secrets
import shutil
import sqlite3
import sys
import tempfile
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any
from urllib.parse import quote

import tomli_w
import tomllib
from fastapi import (
    FastAPI,
    File,
    Form,
    HTTPException,
    Query,
    Request,
    UploadFile,
    status,
)
from fastapi.middleware.cors import CORSMiddleware
from fastapi.openapi.utils import get_openapi
from fastapi.responses import FileResponse, JSONResponse, Response
from pydantic import BaseModel, Field
from starlette.background import BackgroundTask
from starlette.datastructures import Headers

from buildtools.config import detect_payload_format
from buildtools.redaction import SecretRedactor

from .security import build_environment, profile_secrets
from .auth import (
    authenticated_user,
    bootstrap_user,
    hash_password,
    normalize_username,
    token_digest,
    utc_expiry,
    validate_password,
    verify_credentials,
)
from .builder import BuildWorker
from .configuration import (
    load_profile,
    safe_input_suffix,
    schema_document,
    set_toml_value,
    strip_nulls,
    upload_field_allowed,
    validate_constraints,
)
from .database import Database
from .operations import ServiceLock, configure_logging, service_logger
from .settings import Settings
from .resources import (
    QueueFull,
    ResourceBudget,
    ResourceLimitsMiddleware,
    kill_process,
    wait_process,
    tree_bytes,
    write_archive,
)

_PRESET_NAME = re.compile(r"^[A-Za-z0-9_-]+$")
_COPY_CHUNK = 1024 * 1024
_MAX_PROFILE_SIZE = 2 * 1024 * 1024


def _valid_build_id(value: str) -> bool:
    try:
        parsed = uuid.UUID(value)
        return parsed.version == 4 and str(parsed) == value.lower()
    except (ValueError, AttributeError):
        return False


def _preset_path(settings: Settings, name: str) -> Path:
    if not _PRESET_NAME.fullmatch(name):
        raise HTTPException(400, "invalid preset name")
    path = (settings.preset_dir / f"{name}.toml").resolve()
    if not path.is_relative_to(settings.preset_dir) or not path.is_file():
        raise HTTPException(400, "unknown preset")
    return path


def _payload_path(settings: Settings, reference: str) -> Path:
    if not reference or "\\" in reference:
        raise HTTPException(400, "invalid payload reference")
    relative = Path(reference)
    if relative.is_absolute() or any(
        part in {"", ".", ".."} for part in relative.parts
    ):
        raise HTTPException(400, "invalid payload reference")
    candidate = settings.payload_dir / relative
    path = candidate.resolve()
    if (
        candidate.is_symlink()
        or not path.is_relative_to(settings.payload_dir)
        or not path.is_file()
    ):
        raise HTTPException(400, "unknown payload")
    return path


def _preset_default_manifest(settings: Settings, name: str) -> str | None:
    manifest_dir = (settings.preset_dir / "manifests").resolve()
    path = (manifest_dir / f"{name}.toml").resolve()
    if not path.is_relative_to(manifest_dir) or not path.is_file():
        return None
    try:
        content = path.read_text(encoding="utf-8")
        tomllib.loads(content)
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
        raise HTTPException(500, f"preset default manifest is invalid: {exc}") from exc
    return content


def _validate_profile_data(profile: dict[str, Any]) -> dict[str, Any]:
    plugins = profile.get("plugins")
    if not isinstance(plugins, dict) or not plugins:
        raise HTTPException(400, "profile must contain a non-empty [plugins] section")
    payload = profile.get("payload")
    if payload is not None and not isinstance(payload, dict):
        raise HTTPException(400, "[payload] must be a TOML table")
    return profile


def _validate_profile(path: Path, max_bytes: int = _MAX_PROFILE_SIZE) -> dict[str, Any]:
    if path.stat().st_size > max_bytes:
        raise HTTPException(413, "profile exceeds configured limit")
    try:
        profile = load_profile(path)
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise HTTPException(400, f"invalid TOML profile: {exc}") from exc
    return _validate_profile_data(profile)


def _profile_value(profile: dict[str, Any], dotted_path: str) -> Any:
    value: Any = profile
    for part in dotted_path.split("."):
        if not isinstance(value, dict):
            return None
        value = value.get(part)
    return value


def _normalize_managed_paths(
    profile: dict[str, Any], request_dir: Path, payload_path: Path | None
) -> None:
    """Keep every build-readable user file inside this artifact directory."""
    if payload_path is not None:
        set_toml_value(profile, "payload.path", str(payload_path.resolve()))

    inputs_root = (request_dir / "inputs").resolve()
    for field in schema_document()["fields"]:
        if field["type"] != "path":
            continue
        dotted_path = field["tomlPath"]
        value = _profile_value(profile, dotted_path)
        if value in (None, ""):
            continue
        if dotted_path == "payload.path":
            if payload_path is None:
                raise HTTPException(
                    400,
                    "payload.path must be supplied as an upload or payload reference",
                )
            continue
        candidate = Path(value)
        try:
            resolved = candidate.resolve(strict=True)
        except (OSError, RuntimeError) as exc:
            raise HTTPException(
                400, f"{dotted_path} must be supplied as a file upload"
            ) from exc
        if (
            not candidate.is_absolute()
            or candidate.is_symlink()
            or not resolved.is_relative_to(inputs_root)
            or not resolved.is_file()
        ):
            raise HTTPException(400, f"{dotted_path} must be supplied as a file upload")


def _payload_filename(profile: dict[str, Any]) -> str:
    payload = profile.get("payload")
    configured = payload.get("format") if isinstance(payload, dict) else None
    suffixes = {"exe": ".exe", "dll": ".dll", "shellcode": ".bin"}
    try:
        return "payload" + suffixes[configured]
    except KeyError as exc:
        raise HTTPException(400, "payload.format is missing or unsupported") from exc


def _resolve_payload_format(profile: dict[str, Any], input_name: str | None) -> bool:
    payload = profile.get("payload")
    configured = payload.get("format") if isinstance(payload, dict) else None
    detected = detect_payload_format(input_name)
    if detected is not None:
        if configured not in (None, detected):
            suffix = Path(input_name or "").suffix.lower()
            raise HTTPException(
                400, f"payload.format must be {detected!r} for {suffix} payloads"
            )
        if configured is None:
            set_toml_value(profile, "payload.format", detected)
            return True
        return False
    if configured is None:
        suffix = Path(input_name or "").suffix.lower()
        detail = f" for extension {suffix!r}" if suffix else ""
        raise HTTPException(
            400,
            "payload.format must be specified manually"
            f"{detail}; automatic detection supports .exe, .dll, .bin, and .raw",
        )
    return False


async def _save_upload(
    upload: UploadFile,
    destination: Path,
    limit: int,
    budget: ResourceBudget,
) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    size = 0
    try:
        with destination.open("wb") as output:
            while chunk := await upload.read(min(_COPY_CHUNK, limit + 1)):
                size += len(chunk)
                if size > limit:
                    raise HTTPException(413, "uploaded file exceeds configured limit")
                await asyncio.to_thread(budget.check_storage, len(chunk))
                output.write(chunk)
            output.flush()
    except BaseException:
        destination.unlink(missing_ok=True)
        raise


async def _preflight_profile(
    settings: Settings,
    profile_path: Path,
    profile_data: dict[str, Any],
    payload_path: Path | None,
    request_dir: Path,
    budget: ResourceBudget,
) -> None:
    command = [
        sys.executable,
        "veles.py",
        "plan",
        "--config",
        str(profile_path),
        "--cache-dir",
        str(request_dir / "preflight-cache"),
        "--no-color",
    ]
    delivery = profile_data.get("plugins", {}).get("delivery")
    if delivery == "resource" and payload_path is not None:
        command.extend(["--payload-path", str(payload_path)])

    redactor = SecretRedactor(profile_secrets(profile_data))
    process = await asyncio.create_subprocess_exec(
        *command,
        cwd=settings.build_workspace,
        env=build_environment(),
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
        start_new_session=True,
    )
    output = bytearray()
    decoder = codecs.getincrementaldecoder("utf-8")("replace")

    async def drain():
        assert process.stdout is not None
        while chunk := await process.stdout.read(64 * 1024):
            output.extend(redactor.feed(decoder.decode(chunk)).encode("utf-8"))
            del output[:-12000]
        output.extend(
            redactor.feed(decoder.decode(b"", final=True), final=True).encode("utf-8")
        )
        del output[:-12000]

    try:
        await wait_process(process, drain(), min(settings.build_timeout, 60), budget)
    except asyncio.TimeoutError as exc:
        raise HTTPException(422, "configuration preflight timed out") from exc
    finally:
        await kill_process(process)
        await asyncio.to_thread(shutil.rmtree, request_dir / "preflight-cache", True)
    if process.returncode != 0:
        detail = output.decode("utf-8", errors="replace").strip()
        raise HTTPException(
            422,
            {
                "message": "configuration could not be resolved",
                "output": detail,
            },
        )


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = Settings.from_env()
    settings.prepare()
    logger = configure_logging(settings.log_dir)
    service_lock = ServiceLock(settings.service_lock_path)
    try:
        service_lock.acquire()
    except RuntimeError:
        logger.exception(
            "event=service_lock_failed path=%s", settings.service_lock_path
        )
        raise

    task: asyncio.Task | None = None
    try:
        logger.info(
            "event=service_starting workspace=%s data_dir=%s",
            settings.build_workspace,
            settings.data_dir,
        )
        database = Database(settings.database_path)
        interrupted = await database.initialize()
        if await bootstrap_user(
            database, settings.initial_username, settings.initial_password
        ):
            logger.info(
                "event=initial_user_created username=%s",
                settings.initial_username.strip(),
            )
        resources = ResourceBudget(settings)
        worker = BuildWorker(settings, database, resources)
        worker.mark_interrupted_logs(interrupted)
        if interrupted:
            logger.warning(
                "event=jobs_recovered count=%d job_ids=%s",
                len(interrupted),
                ",".join(interrupted),
            )
        task = asyncio.create_task(worker.run(), name="veles-build-worker")
        app.state.settings = settings
        app.state.database = database
        app.state.worker = worker
        app.state.resources = resources
        logger.info("event=service_started")
        yield
    except Exception:
        logger.exception("event=service_failure")
        raise
    finally:
        logger.info("event=service_stopping")
        if task is not None:
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
        logger.info("event=service_stopped")
        service_lock.release()


class PermissiveCORSMiddleware(CORSMiddleware):
    """Allow browser access from any origin, including private-network targets."""

    def preflight_response(self, request_headers: Headers) -> Response:
        response = super().preflight_response(request_headers)
        if request_headers.get("access-control-request-private-network") == "true":
            response.headers["Access-Control-Allow-Private-Network"] = "true"
        return response


app = FastAPI(
    title="Veles deployment service",
    version="1.0.0",
    lifespan=lifespan,
    docs_url="/api/docs",
    redoc_url=None,
    openapi_url="/api/openapi.json",
)

app.add_middleware(ResourceLimitsMiddleware)


@app.exception_handler(QueueFull)
async def queue_full_handler(request: Request, exc: QueueFull):
    return JSONResponse(
        {"detail": "build queue is full"}, status_code=429, headers={"Retry-After": "5"}
    )


@app.middleware("http")
async def require_authentication(request: Request, call_next):
    # Login and CORS preflight are the only anonymous HTTP operations.
    if request.method == "OPTIONS" or request.url.path == "/api/v1/auth/login":
        return await call_next(request)
    try:
        request.state.user = await authenticated_user(request)
    except HTTPException as exc:
        response_headers = dict(exc.headers or {})
        if request.headers.get("Origin"):
            response_headers["Access-Control-Allow-Origin"] = "*"
        return JSONResponse(
            status_code=exc.status_code,
            content={"detail": exc.detail},
            headers=response_headers,
        )
    return await call_next(request)


class Credentials(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=1024)


class NewUser(BaseModel):
    username: str = Field(min_length=3, max_length=64)
    password: str = Field(min_length=12, max_length=1024)


class PasswordChange(BaseModel):
    current_password: str = Field(min_length=1, max_length=1024)
    new_password: str = Field(min_length=12, max_length=1024)


@app.post("/api/v1/auth/login")
async def login(credentials: Credentials, request: Request):
    settings, database = _services(request)
    user = await verify_credentials(
        database, credentials.username, credentials.password
    )
    if user is None:
        raise HTTPException(
            status_code=401,
            detail="invalid username or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
    token = secrets.token_urlsafe(48)
    expires_at = utc_expiry(settings.token_ttl_hours)
    await database.create_token(token_digest(token), user["id"], expires_at)
    return {
        "access_token": token,
        "token_type": "bearer",
        "expires_at": expires_at,
        "user": {"id": user["id"], "username": user["username"]},
    }


@app.get("/api/v1/auth/me")
async def current_user(request: Request):
    user = request.state.user
    return {"id": user.id, "username": user.username}


@app.post("/api/v1/auth/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(request: Request):
    _, database = _services(request)
    await database.delete_token(request.state.user.token_hash)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@app.post("/api/v1/auth/password", status_code=status.HTTP_204_NO_CONTENT)
async def change_password(passwords: PasswordChange, request: Request):
    _, database = _services(request)
    user = await verify_credentials(
        database, request.state.user.username, passwords.current_password
    )
    if user is None:
        raise HTTPException(400, "current password is incorrect")
    try:
        validate_password(passwords.new_password)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    password_hash = await asyncio.to_thread(hash_password, passwords.new_password)
    await database.change_password(request.state.user.id, password_hash)
    service_logger().info(
        "event=password_changed username=%s", request.state.user.username
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@app.post("/api/v1/users", status_code=status.HTTP_201_CREATED)
async def create_user(user: NewUser, request: Request):
    _, database = _services(request)
    try:
        username = normalize_username(user.username)
        validate_password(user.password)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    password_hash = await asyncio.to_thread(hash_password, user.password)
    try:
        created = await database.create_user(
            username, password_hash, request.state.user.id
        )
    except sqlite3.IntegrityError as exc:
        raise HTTPException(409, "username already exists") from exc
    service_logger().info(
        "event=user_created username=%s created_by=%s",
        username,
        request.state.user.username,
    )
    return created


def _services(request: Request) -> tuple[Settings, Database]:
    return request.app.state.settings, request.app.state.database


async def _known_build(database: Database, build_id: str) -> dict:
    if not _valid_build_id(build_id):
        raise HTTPException(404, "build not found")
    build = await database.get_build(build_id)
    if build is None:
        raise HTTPException(404, "build not found")
    return build


def _build_summary(build: dict) -> dict[str, Any]:
    build_id = build["id"]
    return {
        "id": build_id,
        "status": build["status"],
        "message": build["message"],
        "profile_source": build["profile_source"],
        "preset_name": build["preset_name"],
        "output_plugin": build.get("output_plugin"),
        "output_count": build["output_count"],
        "exit_code": build["exit_code"],
        "created_at": build["created_at"],
        "started_at": build["started_at"],
        "finished_at": build["finished_at"],
        "status_url": f"/api/v1/artifacts/{build_id}/status",
        "log_url": f"/api/v1/artifacts/{build_id}/log",
        "download_url": (
            f"/api/v1/artifacts/{build_id}/download"
            if build["status"] == "succeeded"
            else None
        ),
    }


@app.get("/api/v1/health")
async def health(request: Request):
    _, database = _services(request)
    try:
        await database.ping()
    except Exception:
        return JSONResponse(
            status_code=503, content={"api": "running", "database": "unavailable"}
        )
    return {"api": "running", "database": "accessible"}


@app.get("/api/v1/schema")
async def configuration_schema():
    return schema_document()


@app.get("/api/v1/payloads")
async def payloads(request: Request):
    settings, _ = _services(request)
    files = []
    if settings.payload_dir.is_dir():
        for path in settings.payload_dir.rglob("*"):
            if not path.is_file() or path.is_symlink():
                continue
            resolved = path.resolve()
            if not resolved.is_relative_to(settings.payload_dir):
                continue
            reference = path.relative_to(settings.payload_dir).as_posix()
            files.append(
                {
                    "value": reference,
                    "label": reference,
                    "size": path.stat().st_size,
                    "url": f"/api/v1/payloads/{quote(reference, safe='/')}",
                }
            )
    return {"files": sorted(files, key=lambda item: item["label"].lower())}


@app.get("/api/v1/payloads/{reference:path}")
async def payload_file(reference: str, request: Request):
    settings, _ = _services(request)
    path = _payload_path(settings, reference)
    return FileResponse(path, filename=path.name)


@app.get("/api/v1/presets")
async def presets(request: Request):
    settings, _ = _services(request)
    names = []
    if settings.preset_dir.is_dir():
        for path in settings.preset_dir.glob("*.toml"):
            name = path.stem
            if _PRESET_NAME.fullmatch(name):
                resolved = path.resolve()
                if resolved.is_relative_to(settings.preset_dir) and resolved.is_file():
                    names.append(name)
    return {"presets": sorted(names)}


@app.get("/api/v1/presets/{name}")
async def preset_configuration(name: str, request: Request):
    settings, _ = _services(request)
    path = _preset_path(settings, name)
    try:
        configuration = load_profile(path)
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise HTTPException(500, f"preset is invalid: {exc}") from exc
    return {
        "name": name,
        "configuration": configuration,
        "default_manifest_toml": _preset_default_manifest(settings, name),
    }


@app.post("/api/v1/configuration/import")
async def import_configuration(request: Request, profile: UploadFile = File(...)):
    try:
        limit = request.app.state.settings.max_profile_bytes
        content = await profile.read(limit + 1)
        if len(content) > limit:
            raise HTTPException(413, "profile exceeds configured limit")
        try:
            decoded = content.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise HTTPException(400, "profile must be UTF-8 text") from exc
        try:
            configuration = tomllib.loads(decoded)
        except tomllib.TOMLDecodeError as exc:
            raise HTTPException(400, f"invalid TOML profile: {exc}") from exc
        return {"configuration": _validate_profile_data(configuration)}
    finally:
        await profile.close()


@app.post("/api/v1/configuration/export")
async def export_configuration(configuration: str = Form(...)):
    try:
        generated = json.loads(configuration)
    except json.JSONDecodeError as exc:
        raise HTTPException(400, f"configuration is not valid JSON: {exc}") from exc
    if not isinstance(generated, dict):
        raise HTTPException(400, "configuration must be a JSON object")
    generated = _validate_profile_data(strip_nulls(generated))
    try:
        content = tomli_w.dumps(generated)
    except (TypeError, ValueError) as exc:
        raise HTTPException(
            400, f"configuration cannot be written as TOML: {exc}"
        ) from exc
    return Response(
        content=content,
        media_type="application/toml; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="veles-profile.toml"'},
    )


@app.get("/api/v1/artifacts")
async def list_artifacts(
    request: Request,
    limit: int = Query(30, ge=1, le=100),
):
    _, database = _services(request)
    builds = await database.list_builds(limit)
    return {"artifacts": [_build_summary(build) for build in builds]}


@app.post(
    "/api/v1/artifacts",
    status_code=status.HTTP_202_ACCEPTED,
)
async def create_artifact(
    request: Request,
    payload: UploadFile | None = File(None),
    payload_reference: str | None = Form(None),
    profile: UploadFile | None = File(None),
    preset: str | None = Form(None),
    configuration: str | None = Form(None),
    attachments: list[UploadFile] | None = File(None),
    attachment_fields: str | None = Form(None),
):
    supplied_sources = sum(
        source is not None for source in (profile, preset, configuration)
    )
    if payload is not None and payload_reference is not None:
        raise HTTPException(400, "supply either payload or payload_reference, not both")
    if supplied_sources != 1:
        raise HTTPException(
            400, "supply exactly one of configuration, profile, or preset"
        )

    settings, database = _services(request)
    build_id = str(uuid.uuid4())
    request_dir = settings.artifacts_dir / build_id
    request_dir.mkdir(parents=False)
    profile_path = request_dir / "profile.toml"
    profile_source = (
        "generated"
        if configuration is not None
        else ("upload" if profile is not None else "preset")
    )
    preset_name = preset if profile_source == "preset" else None
    attachment_uploads = attachments or []
    budget = request.app.state.resources

    try:
        if len(attachment_uploads) > settings.max_attachments:
            raise HTTPException(413, "too many attachments")
        if configuration is not None:
            if len(configuration.encode("utf-8")) > settings.max_profile_bytes:
                raise HTTPException(413, "configuration exceeds configured limit")
            try:
                generated = json.loads(configuration)
            except json.JSONDecodeError as exc:
                raise HTTPException(
                    400, f"configuration is not valid JSON: {exc}"
                ) from exc
            if not isinstance(generated, dict):
                raise HTTPException(400, "configuration must be a JSON object")
            generated = strip_nulls(generated)

            try:
                fields = json.loads(attachment_fields or "[]")
            except json.JSONDecodeError as exc:
                raise HTTPException(400, "attachment_fields is not valid JSON") from exc
            if not isinstance(fields, list) or not all(
                isinstance(item, str) for item in fields
            ):
                raise HTTPException(
                    400, "attachment_fields must be an array of field paths"
                )
            if len(fields) != len(attachment_uploads):
                raise HTTPException(
                    400, "attachment field and file counts do not match"
                )
            if len(fields) != len(set(fields)):
                raise HTTPException(400, "attachment fields must be unique")

            for field_path, upload in zip(fields, attachment_uploads):
                if not upload_field_allowed(field_path):
                    raise HTTPException(
                        400, f"field does not accept an upload: {field_path}"
                    )
                destination = (
                    request_dir
                    / "inputs"
                    / (
                        field_path.replace(".", "_")
                        + safe_input_suffix(upload.filename)
                    )
                )
                await _save_upload(
                    upload, destination, settings.max_upload_bytes, budget
                )
                set_toml_value(generated, field_path, str(destination.resolve()))

            try:
                profile_path.write_text(tomli_w.dumps(generated), encoding="utf-8")
            except (TypeError, ValueError) as exc:
                raise HTTPException(
                    400, f"configuration cannot be written as TOML: {exc}"
                ) from exc
        elif profile is not None:
            if attachment_uploads:
                raise HTTPException(
                    400, "attachments require a generated configuration"
                )
            await _save_upload(
                profile, profile_path, settings.max_profile_bytes, budget
            )
        else:
            if attachment_uploads:
                raise HTTPException(
                    400, "attachments require a generated configuration"
                )
            assert preset is not None
            shutil.copy2(_preset_path(settings, preset), profile_path)

        profile_data = _validate_profile(profile_path, settings.max_profile_bytes)
        configured_payload = profile_data.get("payload")
        configured_path = (
            configured_payload.get("path")
            if isinstance(configured_payload, dict)
            and isinstance(configured_payload.get("path"), str)
            else None
        )
        input_name = (
            payload.filename
            if payload is not None
            else payload_reference
            if payload_reference is not None
            else configured_path
        )
        if _resolve_payload_format(profile_data, input_name):
            try:
                profile_path.write_text(tomli_w.dumps(profile_data), encoding="utf-8")
            except (TypeError, ValueError) as exc:
                raise HTTPException(
                    400, f"configuration cannot be written as TOML: {exc}"
                ) from exc
        has_payload = payload is not None or payload_reference is not None
        constraint_errors = validate_constraints(
            profile_data, {"payload.path"} if has_payload else set()
        )
        if constraint_errors:
            raise HTTPException(400, next(iter(constraint_errors.values())))
        payload_path: Path | None = None
        if payload is not None:
            payload_path = request_dir / _payload_filename(profile_data)
            await _save_upload(payload, payload_path, settings.max_upload_bytes, budget)
        elif payload_reference is not None:
            payload_path = request_dir / _payload_filename(profile_data)
            source = _payload_path(settings, payload_reference)
            if source.stat().st_size > settings.max_upload_bytes:
                raise HTTPException(413, "payload exceeds configured limit")
            await asyncio.to_thread(budget.check_storage, source.stat().st_size)
            shutil.copy2(source, payload_path)

        _normalize_managed_paths(profile_data, request_dir, payload_path)
        try:
            profile_path.write_text(tomli_w.dumps(profile_data), encoding="utf-8")
        except (TypeError, ValueError) as exc:
            raise HTTPException(
                400, f"configuration cannot be written as TOML: {exc}"
            ) from exc

        await _preflight_profile(
            settings,
            profile_path,
            profile_data,
            payload_path,
            request_dir,
            request.app.state.resources,
        )
        (request_dir / "build.log").touch()
        output_plugin = profile_data.get("plugins", {}).get("output")
        await database.insert_build(
            build_id,
            profile_source,
            preset_name,
            output_plugin if isinstance(output_plugin, str) else None,
            max_pending=settings.max_pending_builds,
        )
        service_logger().info(
            "event=job_queued job_id=%s profile_source=%s output_plugin=%s",
            build_id,
            profile_source,
            output_plugin if isinstance(output_plugin, str) else "unknown",
        )
    except BaseException:
        shutil.rmtree(request_dir, ignore_errors=True)
        raise
    finally:
        if payload is not None:
            await payload.close()
        if profile is not None:
            await profile.close()
        for upload in attachment_uploads:
            await upload.close()

    return _build_summary(await _known_build(database, build_id))


@app.get("/api/v1/artifacts/{build_id}/status")
async def artifact_status(build_id: str, request: Request):
    _, database = _services(request)
    return _build_summary(await _known_build(database, build_id))


@app.post("/api/v1/artifacts/{build_id}/cancel")
async def cancel_artifact(build_id: str, request: Request):
    _, database = _services(request)
    build = await _known_build(database, build_id)
    if build["status"] not in {"queued", "building"}:
        raise HTTPException(409, "only queued or building artifacts can be cancelled")
    worker: BuildWorker = request.app.state.worker
    if not await worker.cancel(build_id):
        raise HTTPException(409, "build can no longer be cancelled")
    service_logger().info("event=job_cancelled job_id=%s", build_id)
    return _build_summary(await _known_build(database, build_id))


@app.post(
    "/api/v1/artifacts/{build_id}/retry",
    status_code=status.HTTP_202_ACCEPTED,
)
async def retry_artifact(build_id: str, request: Request):
    settings, database = _services(request)
    build = await _known_build(database, build_id)
    if build["status"] not in {"failed", "cancelled"}:
        raise HTTPException(409, "only failed or cancelled artifacts can be retried")

    source_dir = settings.artifacts_dir / build_id
    new_id = str(uuid.uuid4())
    request_dir = settings.artifacts_dir / new_id
    request_dir.mkdir(parents=False)
    profile_path = request_dir / "profile.toml"
    try:
        _validate_profile(source_dir / "profile.toml", settings.max_profile_bytes)
        input_size = tree_bytes(source_dir / "inputs")
        source_payloads = [
            path for path in source_dir.glob("payload.*") if path.is_file()
        ]
        if len(source_payloads) > 1:
            raise HTTPException(500, "artifact contains multiple payload files")
        source_payload = source_payloads[0] if source_payloads else None
        if source_payload is not None:
            if source_payload.stat().st_size > settings.max_upload_bytes:
                raise HTTPException(413, "payload exceeds configured limit")
            input_size += source_payload.stat().st_size
        if input_size > settings.max_request_bytes:
            raise HTTPException(413, "retry inputs exceed configured request limit")
        await asyncio.to_thread(request.app.state.resources.check_storage, input_size)
        shutil.copy2(source_dir / "profile.toml", profile_path)
        # Retention may remove the original job: retries must own attachments.
        source_inputs = source_dir / "inputs"
        if source_inputs.is_dir():
            shutil.copytree(source_inputs, request_dir / "inputs")
        payload_path: Path | None = None
        if source_payload is not None:
            payload_path = request_dir / source_payload.name
            shutil.copy2(source_payload, payload_path)
        profile_data = _validate_profile(profile_path, settings.max_profile_bytes)

        def relocate(value):
            if isinstance(value, dict):
                return {key: relocate(item) for key, item in value.items()}
            if isinstance(value, list):
                return [relocate(item) for item in value]
            prefix = str(source_inputs.resolve()) + "/"
            if isinstance(value, str) and value.startswith(prefix):
                return str(request_dir / "inputs" / value[len(prefix) :])
            return value

        profile_data = relocate(profile_data)
        _normalize_managed_paths(profile_data, request_dir, payload_path)
        profile_path.write_text(tomli_w.dumps(profile_data), encoding="utf-8")
        await _preflight_profile(
            settings,
            profile_path,
            profile_data,
            payload_path,
            request_dir,
            request.app.state.resources,
        )
        (request_dir / "build.log").touch()
        await database.insert_build(
            new_id,
            "retry",
            build.get("preset_name"),
            build.get("output_plugin"),
            max_pending=settings.max_pending_builds,
        )
        service_logger().info(
            "event=job_queued job_id=%s profile_source=retry retry_of=%s "
            "output_plugin=%s",
            new_id,
            build_id,
            build.get("output_plugin") or "unknown",
        )
    except BaseException:
        shutil.rmtree(request_dir, ignore_errors=True)
        raise

    return _build_summary(await _known_build(database, new_id))


@app.get("/api/v1/artifacts/{build_id}/log")
async def artifact_log(
    build_id: str,
    request: Request,
    offset: int | None = Query(None, ge=0),
):
    settings, database = _services(request)
    await _known_build(database, build_id)
    log_path = settings.artifacts_dir / build_id / "build.log"
    if not log_path.is_file():
        return Response(
            content=b"",
            media_type="text/plain",
            headers={"X-Log-Offset": "0"},
        )
    if offset is None:
        return FileResponse(log_path, media_type="text/plain")
    size = log_path.stat().st_size
    start = min(offset, size)
    with log_path.open("rb") as log:
        log.seek(start)
        content = log.read(1024 * 1024)
    return Response(
        content=content,
        media_type="text/plain",
        headers={"X-Log-Offset": str(start + len(content))},
    )


@app.get("/api/v1/artifacts/{build_id}/download")
async def artifact_download(build_id: str, request: Request):
    settings, database = _services(request)
    build = await _known_build(database, build_id)
    if build["status"] != "succeeded":
        raise HTTPException(409, "build is not successful")

    dist_dir = settings.artifacts_dir / build_id / "dist"
    files = [
        path for path in dist_dir.rglob("*") if path.is_file() and not path.is_symlink()
    ]
    if not files:
        raise HTTPException(409, "successful build outputs are unavailable")
    files.sort(key=lambda path: path.relative_to(dist_dir).as_posix())
    if len(files) == 1:
        output = files[0]
        return FileResponse(output, filename=output.name)

    archive_bytes = sum(path.stat().st_size for path in files)
    await asyncio.to_thread(request.app.state.resources.check_storage, archive_bytes)
    download_name = f"{files[0].stem}-outputs.zip"
    fd, archive_name = tempfile.mkstemp(
        prefix=f"{build_id}-", suffix=".zip", dir=settings.data_dir
    )
    try:
        import os

        os.close(fd)
        await write_archive(files, dist_dir, archive_name, request.app.state.resources)
    except asyncio.TimeoutError as exc:
        Path(archive_name).unlink(missing_ok=True)
        raise HTTPException(503, "download archive creation timed out") from exc
    except BaseException:
        Path(archive_name).unlink(missing_ok=True)
        raise
    return FileResponse(
        archive_name,
        media_type="application/zip",
        filename=download_name,
        background=BackgroundTask(Path(archive_name).unlink, missing_ok=True),
    )


fastapi_app = app


def authenticated_openapi():
    if fastapi_app.openapi_schema is not None:
        return fastapi_app.openapi_schema
    document = get_openapi(
        title=fastapi_app.title,
        version=fastapi_app.version,
        routes=fastapi_app.routes,
    )
    document.setdefault("components", {}).setdefault("securitySchemes", {})[
        "BearerAuth"
    ] = {"type": "http", "scheme": "bearer"}
    document["security"] = [{"BearerAuth": []}]
    document["paths"]["/api/v1/auth/login"]["post"]["security"] = []
    fastapi_app.openapi_schema = document
    return document


fastapi_app.openapi = authenticated_openapi

# Wrap the entire application so even uncaught 500 responses include CORS
# headers. Starlette's normal add_middleware path places its error handler
# outside CORS, which causes browsers to hide those responses as CORS errors.
app = PermissiveCORSMiddleware(
    fastapi_app,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-Log-Offset", "Content-Disposition"],
)
