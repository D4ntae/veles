"""Service-side admission, storage and streaming limits (not an OS sandbox)."""

from __future__ import annotations

import asyncio
import os
import shutil
import signal
import tempfile
import threading
import time
import uuid
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi import HTTPException
from starlette.responses import JSONResponse

from .settings import Settings


class QueueFull(Exception):
    pass


def tree_bytes(root: Path) -> int:
    total = 0
    for directory, _, files in os.walk(root, followlinks=False):
        for name in files:
            try:
                path = Path(directory) / name
                if not path.is_symlink():
                    total += path.stat().st_size
            except FileNotFoundError:
                continue
    return total


def append_log(log, content: bytes, limit: int) -> None:
    """Cap all writes, including diagnostics and restart markers."""
    remaining = max(0, limit - log.tell())
    if remaining:
        marker = b"\n--- Log truncated at configured byte limit ---\n"
        if len(content) > remaining and remaining >= len(marker):
            content = content[: remaining - len(marker)] + marker
        log.write(content[:remaining])
        log.flush()


async def kill_process(process) -> None:
    try:
        os.killpg(process.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    # A full stdout pipe can delay asyncio's wait() even after SIGKILL.
    try:
        await asyncio.wait_for(process.wait(), timeout=5)
    except asyncio.TimeoutError:
        pass


async def wait_process(process, drain, timeout: float, budget) -> int:
    pump = asyncio.create_task(drain)

    async def complete():
        await asyncio.gather(process.wait(), pump)
        return process.returncode

    async def guard():
        while True:
            await asyncio.to_thread(budget.check_storage)
            await asyncio.sleep(1)

    completion = asyncio.create_task(complete())
    monitor = asyncio.create_task(guard())
    try:
        async with asyncio.timeout(timeout):
            done, _ = await asyncio.wait(
                (completion, monitor), return_when=asyncio.FIRST_COMPLETED
            )
            for task in done:
                task.result()
            return await completion
    finally:
        await kill_process(process)
        completion.cancel()
        monitor.cancel()
        pump.cancel()
        await asyncio.gather(completion, monitor, pump, return_exceptions=True)
        # A failed log writer must not leave a paused pipe and unreaped process.
        async with asyncio.timeout(5):
            if process.stdout is not None:
                while await process.stdout.read(64 * 1024):
                    pass
            await process.wait()


async def write_archive(
    files: list[Path], root: Path, destination: str, budget
) -> None:
    """Keep compression off the event loop and stop work on timeout/disconnect."""
    stop = threading.Event()

    def write():
        with zipfile.ZipFile(
            destination, "w", compression=zipfile.ZIP_DEFLATED
        ) as archive:
            for path in files:
                with (
                    path.open("rb") as source,
                    archive.open(
                        path.relative_to(root).as_posix(), "w", force_zip64=True
                    ) as output,
                ):
                    while chunk := source.read(1024 * 1024):
                        if stop.is_set():
                            return
                        if (
                            shutil.disk_usage(budget.settings.data_dir).free
                            < budget.settings.min_free_bytes
                        ):
                            raise HTTPException(507, "insufficient free disk space")
                        output.write(chunk)

    task = asyncio.create_task(asyncio.to_thread(write))
    try:
        await asyncio.wait_for(asyncio.shield(task), timeout=120)
    except BaseException:
        stop.set()
        await asyncio.gather(task, return_exceptions=True)
        raise


class ResourceBudget:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.submissions = 0
        self.lock = asyncio.Lock()
        self._last_cleanup: datetime | None = None

    def check_storage(self, reserve: int = 0) -> None:
        settings = self.settings
        if tree_bytes(settings.artifacts_dir) + reserve > settings.max_artifact_bytes:
            raise HTTPException(507, "artifact storage quota exceeded")
        for path in (
            settings.data_dir,
            settings.build_workspace,
            Path(tempfile.gettempdir()),
        ):
            if shutil.disk_usage(path).free < settings.min_free_bytes + reserve:
                raise HTTPException(507, "insufficient free disk space")

    async def cleanup(self, database) -> None:
        # No retention deletion while an upload/retry is copying inputs. Called
        # between jobs, never while a worker might still be using cancelled inputs.
        async with self.lock:
            now = datetime.now(timezone.utc)
            if self.submissions or (
                self._last_cleanup and (now - self._last_cleanup).total_seconds() < 60
            ):
                return
            cutoff = (
                (now - timedelta(hours=self.settings.artifact_retention_hours))
                .isoformat(timespec="seconds")
                .replace("+00:00", "Z")
            )
            for build_id in await database.expired_builds(cutoff):
                # Never trust database contents as a filesystem path.
                try:
                    if str(uuid.UUID(build_id)) != build_id:
                        continue
                except ValueError:
                    continue
                path = self.settings.artifacts_dir / build_id
                await asyncio.to_thread(shutil.rmtree, path, True)
                if not path.exists():
                    await database.delete_expired_build(build_id, cutoff)
            # Recover abandoned upload directories after crashes as well.
            cutoff_time = (
                now.timestamp() - self.settings.artifact_retention_hours * 3600
            )
            for path in self.settings.artifacts_dir.iterdir():
                try:
                    if str(uuid.UUID(path.name)) != path.name:
                        continue
                except ValueError:
                    continue
                if (
                    path.is_dir()
                    and not path.is_symlink()
                    and path.stat().st_mtime < cutoff_time
                ):
                    if await database.get_build(path.name) is None:
                        await asyncio.to_thread(shutil.rmtree, path, True)
            for path in self.settings.data_dir.glob("*.zip"):
                try:
                    if (
                        str(uuid.UUID(path.name[:36])) != path.name[:36]
                        or path.name[36:37] != "-"
                    ):
                        continue
                except ValueError:
                    continue
                if (
                    path.is_file()
                    and not path.is_symlink()
                    and path.stat().st_mtime < cutoff_time
                ):
                    path.unlink(missing_ok=True)
            self._last_cleanup = now


class ResourceLimitsMiddleware:
    """Bound the actual ASGI body before multipart spooling, even when chunked."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        state = scope["app"].state
        settings = state.settings
        budget = state.resources
        path = scope["path"]
        submission = scope["method"] == "POST" and (
            path == "/api/v1/artifacts" or path.endswith("/retry")
        )
        limited_operation = (
            submission
            or (
                scope["method"] == "POST"
                and path
                in {"/api/v1/configuration/import", "/api/v1/configuration/export"}
            )
            or (scope["method"] == "GET" and path.endswith("/download"))
        )
        acquired = False
        started = False
        received = 0
        body_deadline = time.monotonic() + 120

        async def limited_receive():
            nonlocal received
            try:
                remaining = body_deadline - time.monotonic()
                if remaining <= 0:
                    raise HTTPException(408, "request body deadline exceeded")
                message = await asyncio.wait_for(receive(), timeout=min(30, remaining))
            except asyncio.TimeoutError as exc:
                raise HTTPException(408, "request body stalled") from exc
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > settings.max_request_bytes:
                    raise HTTPException(413, "request body exceeds configured limit")
            return message

        async def tracked_send(message):
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
            await send(message)

        try:
            for key, value in scope.get("headers", []):
                if key.lower() == b"content-length":
                    try:
                        length = int(value)
                    except ValueError as exc:
                        raise HTTPException(400, "invalid Content-Length") from exc
                    if length < 0:
                        raise HTTPException(400, "invalid Content-Length")
                    if length > settings.max_request_bytes:
                        raise HTTPException(
                            413, "request body exceeds configured limit"
                        )
            if limited_operation:
                async with budget.lock:
                    if budget.submissions >= settings.max_submissions:
                        raise HTTPException(
                            429,
                            "too many concurrent resource operations",
                            headers={"Retry-After": "5"},
                        )
                    budget.submissions += 1
                    acquired = True
                # Reads remain available when storage is full. Uploads reserve
                # room before the multipart parser can spool them to disk.
                if submission or path == "/api/v1/configuration/import":
                    await asyncio.to_thread(
                        budget.check_storage,
                        settings.max_request_bytes * settings.max_submissions,
                    )
                if (
                    submission
                    and await state.database.pending_builds()
                    >= settings.max_pending_builds
                ):
                    raise HTTPException(
                        429, "build queue is full", headers={"Retry-After": "5"}
                    )
            await self.app(scope, limited_receive, tracked_send)
        except HTTPException as exc:
            if started:
                raise
            await JSONResponse(
                {"detail": exc.detail},
                status_code=exc.status_code,
                headers=exc.headers,
            )(scope, receive, send)
        finally:
            if acquired:
                async with budget.lock:
                    budget.submissions -= 1
