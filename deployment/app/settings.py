from __future__ import annotations

import math
import os
from dataclasses import dataclass
from pathlib import Path


_REPOSITORY_ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class Settings:
    data_dir: Path
    preset_dir: Path
    payload_dir: Path
    build_workspace: Path
    build_timeout: float
    poll_interval: float
    initial_username: str
    initial_password: str | None
    token_ttl_hours: int
    max_request_bytes: int = 128 * 1024 * 1024
    max_upload_bytes: int = 64 * 1024 * 1024
    max_profile_bytes: int = 2 * 1024 * 1024
    max_attachments: int = 16
    max_submissions: int = 2
    max_pending_builds: int = 20
    max_build_log_bytes: int = 10 * 1024 * 1024
    max_artifact_bytes: int = 10 * 1024 * 1024 * 1024
    min_free_bytes: int = 512 * 1024 * 1024
    artifact_retention_hours: int = 168

    @property
    def database_path(self) -> Path:
        return self.data_dir / "builds.db"

    @property
    def artifacts_dir(self) -> Path:
        return self.data_dir / "artifacts"

    @property
    def log_dir(self) -> Path:
        return self.data_dir / "logs"

    @property
    def service_lock_path(self) -> Path:
        return self.data_dir / "service.lock"

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            data_dir=Path(os.getenv("VELES_DATA_DIR", "/data")).resolve(),
            preset_dir=Path(
                os.getenv(
                    "VELES_PRESET_DIR", str(_REPOSITORY_ROOT / "deployment/presets")
                )
            ).resolve(),
            payload_dir=Path(
                os.getenv("VELES_PAYLOAD_DIR", str(_REPOSITORY_ROOT / "payloads"))
            ).resolve(),
            build_workspace=Path(
                os.getenv("VELES_BUILD_WORKSPACE", str(_REPOSITORY_ROOT))
            ).resolve(),
            build_timeout=float(os.getenv("VELES_BUILD_TIMEOUT", "900")),
            poll_interval=float(os.getenv("VELES_QUEUE_POLL_INTERVAL", "1")),
            initial_username=os.getenv("VELES_INITIAL_USERNAME", "veles"),
            initial_password=os.getenv("VELES_INITIAL_PASSWORD"),
            token_ttl_hours=int(os.getenv("VELES_TOKEN_TTL_HOURS", "12")),
            **{
                name: int(os.getenv(f"VELES_{name.upper()}", str(field.default)))
                for name, field in cls.__dataclass_fields__.items()
                if name.startswith("max_")
                or name in {"min_free_bytes", "artifact_retention_hours"}
            },
        )

    def prepare(self) -> None:
        if (
            not math.isfinite(self.build_timeout)
            or not math.isfinite(self.poll_interval)
            or self.build_timeout <= 0
            or self.poll_interval <= 0
        ):
            raise ValueError(
                "build timeout and queue poll interval must be finite and positive"
            )
        if self.token_ttl_hours <= 0:
            raise ValueError("token TTL must be positive")
        for name in self.__dataclass_fields__:
            if (
                name.startswith("max_")
                or name in {"min_free_bytes", "artifact_retention_hours"}
            ) and getattr(self, name) <= 0:
                raise ValueError(f"{name} must be positive")
        if self.max_upload_bytes > self.max_request_bytes:
            raise ValueError("max_upload_bytes must not exceed max_request_bytes")
        if self.max_artifact_bytes < self.max_request_bytes * self.max_submissions:
            raise ValueError(
                "artifact quota must accommodate all concurrent request reservations"
            )
        if not (self.build_workspace / "veles.py").is_file():
            raise ValueError(f"Veles workspace is invalid: {self.build_workspace}")
        # Profiles and database contents include credentials and other secrets.
        for directory in (self.data_dir, self.artifacts_dir, self.log_dir):
            directory.mkdir(mode=0o700, parents=True, exist_ok=True)
            directory.chmod(0o700)
