from __future__ import annotations

import asyncio
import codecs
import shutil
import stat
import sys
import time
import traceback
import uuid
from pathlib import Path

import tomllib

from buildtools.redaction import SecretRedactor

from .security import build_environment, profile_secrets
from .database import Database
from .operations import service_logger
from .settings import Settings
from .resources import ResourceBudget, append_log, kill_process, wait_process

_RESTART_SEPARATOR = b"\n--- Build interrupted and requeued after server restart ---\n"


class BuildWorker:
    def __init__(
        self,
        settings: Settings,
        database: Database,
        resources: ResourceBudget | None = None,
    ):
        self.settings = settings
        self.database = database
        self.resources = resources or ResourceBudget(settings)
        self._process: asyncio.subprocess.Process | None = None
        self._build_id: str | None = None
        self._cancel_requested = False

    def artifact_dir(self, build_id: str) -> Path:
        return self.settings.artifacts_dir / build_id

    def mark_interrupted_logs(self, build_ids: list[str]) -> None:
        for build_id in build_ids:
            try:
                if str(uuid.UUID(build_id)) != build_id:
                    raise ValueError
            except (ValueError, AttributeError):
                service_logger().error(
                    "event=invalid_recovered_job_id job_id=%r", build_id
                )
                continue
            log_path = self.artifact_dir(build_id) / "build.log"
            log_path.parent.mkdir(parents=True, exist_ok=True)
            with log_path.open("ab") as log:
                append_log(log, _RESTART_SEPARATOR, self.settings.max_build_log_bytes)

    async def _kill_process(self) -> None:
        if self._process is not None:
            await kill_process(self._process)

    async def cancel(self, build_id: str) -> bool:
        cancelled = await self.database.cancel(build_id)
        if cancelled and self._build_id == build_id:
            self._cancel_requested = True
            await self._kill_process()
        return cancelled

    async def run(self) -> None:
        while True:
            try:
                await self.resources.cleanup(self.database)
                build = await self.database.claim_oldest()
                if build is None:
                    await asyncio.sleep(self.settings.poll_interval)
                    continue
                await self._run_build(build)
            except asyncio.CancelledError:
                await self._kill_process()
                raise
            except Exception:
                # A transient queue/database error must not permanently stop the worker.
                service_logger().exception("event=worker_loop_error")
                await asyncio.sleep(self.settings.poll_interval)

    def _prepare_workspace(self, build_id: str) -> tuple[Path, Path, Path]:
        workspace = self.settings.build_workspace
        request_dir = self.artifact_dir(build_id)
        dist_dir = request_dir / "dist"
        cache_dir = workspace / "cache"

        shutil.rmtree(cache_dir, ignore_errors=True)
        for generated in (
            workspace / "compile_commands.json",
            workspace / "compile_flags.txt",
        ):
            generated.unlink(missing_ok=True)
        shutil.copy2(request_dir / "profile.toml", workspace / "build.toml")
        uploaded_payloads = [
            path for path in request_dir.glob("payload.*") if path.is_file()
        ]
        if len(uploaded_payloads) > 1:
            raise ValueError("artifact contains multiple payload files")
        uploaded_payload = uploaded_payloads[0] if uploaded_payloads else None
        payload_name = (
            uploaded_payload.name if uploaded_payload is not None else "payload.bin"
        )
        payload_path = cache_dir / "deployment-input" / payload_name
        if uploaded_payload is not None:
            payload_path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(uploaded_payload, payload_path)
        shutil.rmtree(dist_dir, ignore_errors=True)
        dist_dir.mkdir(parents=True)
        return workspace, payload_path, dist_dir

    @staticmethod
    def _regular_outputs(dist_dir: Path) -> list[Path]:
        root = dist_dir.resolve()
        outputs: list[Path] = []
        for path in dist_dir.rglob("*"):
            mode = path.lstat().st_mode
            if stat.S_ISLNK(mode):
                raise ValueError(
                    f"output contains a symbolic link: {path.relative_to(dist_dir)}"
                )
            if stat.S_ISREG(mode):
                if not path.resolve().is_relative_to(root):
                    raise ValueError(f"output escaped dist directory: {path}")
                outputs.append(path)
        return outputs

    async def _stream_output(
        self, stream: asyncio.StreamReader, log, secrets: tuple[str, ...] = ()
    ) -> None:
        decoder = codecs.getincrementaldecoder("utf-8")("replace")
        redactor = SecretRedactor(secrets)
        while chunk := await stream.read(64 * 1024):
            output = redactor.feed(decoder.decode(chunk)).encode("utf-8")
            append_log(log, output, self.settings.max_build_log_bytes)
        output = redactor.feed(decoder.decode(b"", final=True), final=True)
        append_log(log, output.encode("utf-8"), self.settings.max_build_log_bytes)

    async def _run_build(self, build: dict) -> None:
        build_id = build["id"]
        self._build_id = build_id
        self._cancel_requested = False
        request_dir = self.artifact_dir(build_id)
        log_path = request_dir / "build.log"
        exit_code: int | None = None
        started = time.monotonic()
        logger = service_logger()
        logger.info("event=job_started job_id=%s", build_id)
        try:
            await asyncio.to_thread(self.resources.check_storage)
            workspace, payload_path, dist_dir = self._prepare_workspace(build_id)
            if self._cancel_requested:
                return
            await self.database.set_message(build_id, "Compiling")
            command = [
                sys.executable,
                "veles.py",
                "build",
                "-vv",
                "--no-color",
                "--dist-dir",
                str(dist_dir),
            ]
            with (workspace / "build.toml").open("rb") as profile_file:
                profile = tomllib.load(profile_file)
            if profile.get("plugins", {}).get("delivery") == "resource":
                command.extend(["--payload-path", str(payload_path)])
            secrets = profile_secrets(profile)
            env = build_environment()
            with log_path.open("ab") as log:
                log.flush()
                self._process = await asyncio.create_subprocess_exec(
                    *command,
                    cwd=workspace,
                    env=env,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.STDOUT,
                    start_new_session=True,
                )
                if self._cancel_requested:
                    await self._kill_process()
                assert self._process.stdout is not None
                try:
                    exit_code = await wait_process(
                        self._process,
                        self._stream_output(self._process.stdout, log, secrets),
                        self.settings.build_timeout,
                        self.resources,
                    )
                except asyncio.TimeoutError:
                    message = (
                        f"Build timed out after {self.settings.build_timeout:g} seconds"
                    )
                    append_log(
                        log,
                        (message + "\n").encode(),
                        self.settings.max_build_log_bytes,
                    )
                    await self.database.fail(build_id, message, None)
                    logger.warning(
                        "event=job_timed_out job_id=%s duration_seconds=%.3f",
                        build_id,
                        time.monotonic() - started,
                    )
                    return

            await asyncio.to_thread(self.resources.check_storage)
            if self._cancel_requested:
                logger.info(
                    "event=job_stopped_after_cancellation job_id=%s "
                    "duration_seconds=%.3f",
                    build_id,
                    time.monotonic() - started,
                )
                return
            if exit_code != 0:
                await self.database.fail(
                    build_id, f"Build exited with status {exit_code}", exit_code
                )
                logger.warning(
                    "event=job_failed job_id=%s duration_seconds=%.3f exit_code=%d",
                    build_id,
                    time.monotonic() - started,
                    exit_code,
                )
                return

            await self.database.set_message(build_id, "Finalizing output")
            outputs = self._regular_outputs(dist_dir)
            if not outputs:
                raise ValueError("build completed without any regular files in dist")
            await self.database.succeed(build_id, len(outputs))
            logger.info(
                "event=job_succeeded job_id=%s duration_seconds=%.3f "
                "output_count=%d exit_code=0",
                build_id,
                time.monotonic() - started,
                len(outputs),
            )
        except asyncio.CancelledError:
            await self._kill_process()
            logger.warning(
                "event=job_interrupted job_id=%s duration_seconds=%.3f",
                build_id,
                time.monotonic() - started,
            )
            raise
        except Exception as exc:
            await self._kill_process()
            request_dir.mkdir(parents=True, exist_ok=True)
            with log_path.open("ab") as log:
                append_log(
                    log,
                    ("\nWorker exception:\n" + traceback.format_exc()).encode(),
                    self.settings.max_build_log_bytes,
                )
            await self.database.fail(build_id, f"Build worker error: {exc}", exit_code)
            logger.exception(
                "event=job_worker_error job_id=%s duration_seconds=%.3f exit_code=%s",
                build_id,
                time.monotonic() - started,
                exit_code,
            )
        finally:
            self._process = None
            self._build_id = None
            self._cancel_requested = False
