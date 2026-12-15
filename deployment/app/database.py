from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path

import aiosqlite

from .resources import QueueFull


SCHEMA = """
CREATE TABLE IF NOT EXISTS builds (
    id TEXT PRIMARY KEY,
    status TEXT NOT NULL,
    message TEXT NOT NULL,
    profile_source TEXT NOT NULL,
    preset_name TEXT,
    output_plugin TEXT,
    output_count INTEGER,
    exit_code INTEGER,
    created_at TEXT NOT NULL,
    started_at TEXT,
    finished_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_builds_queue ON builds(status, created_at);

CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL COLLATE NOCASE UNIQUE,
    password_hash TEXT NOT NULL,
    created_at TEXT NOT NULL,
    created_by INTEGER REFERENCES users(id)
);
CREATE TABLE IF NOT EXISTS auth_tokens (
    token_hash TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_auth_tokens_expiry ON auth_tokens(expires_at);
"""


def utc_now() -> str:
    return (
        datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    )


class Database:
    def __init__(self, path: Path):
        self.path = path

    @asynccontextmanager
    async def connect(self):
        db = await aiosqlite.connect(self.path)
        try:
            db.row_factory = aiosqlite.Row
            await db.execute("PRAGMA foreign_keys=ON")
            await db.execute("PRAGMA busy_timeout=5000")
            yield db
        finally:
            await db.close()

    async def initialize(self) -> list[str]:
        async with self.connect() as db:
            await db.execute("PRAGMA journal_mode=WAL")
            await db.executescript(SCHEMA)
            columns = {
                row["name"]
                for row in await (
                    await db.execute("PRAGMA table_info(builds)")
                ).fetchall()
            }
            if "output_plugin" not in columns:
                await db.execute("ALTER TABLE builds ADD COLUMN output_plugin TEXT")
            cursor = await db.execute("SELECT id FROM builds WHERE status = 'building'")
            interrupted = [row["id"] for row in await cursor.fetchall()]
            await db.execute(
                """UPDATE builds SET status='queued',
                   message='Requeued after server restart', started_at=NULL
                   WHERE status='building'"""
            )
            await db.commit()
        return interrupted

    async def ping(self) -> None:
        async with self.connect() as db:
            await (await db.execute("SELECT 1")).fetchone()

    async def has_users(self) -> bool:
        async with self.connect() as db:
            row = await (
                await db.execute("SELECT EXISTS(SELECT 1 FROM users) AS present")
            ).fetchone()
            return bool(row["present"])

    async def ensure_initial_user(self, username: str, password_hash: str) -> bool:
        """Create the deployment bootstrap user only when the user table is empty."""
        async with self.connect() as db:
            await db.execute("BEGIN IMMEDIATE")
            count = (
                await (
                    await db.execute("SELECT COUNT(*) AS count FROM users")
                ).fetchone()
            )["count"]
            if count:
                await db.commit()
                return False
            await db.execute(
                "INSERT INTO users (username,password_hash,created_at) VALUES (?,?,?)",
                (username, password_hash, utc_now()),
            )
            await db.commit()
            return True

    async def create_user(
        self, username: str, password_hash: str, created_by: int
    ) -> dict:
        async with self.connect() as db:
            cursor = await db.execute(
                "INSERT INTO users (username,password_hash,created_at,created_by) VALUES (?,?,?,?)",
                (username, password_hash, utc_now(), created_by),
            )
            await db.commit()
            return {"id": cursor.lastrowid, "username": username}

    async def get_user(self, username: str) -> dict | None:
        async with self.connect() as db:
            row = await (
                await db.execute(
                    "SELECT * FROM users WHERE username=? COLLATE NOCASE", (username,)
                )
            ).fetchone()
            return dict(row) if row else None

    async def create_token(
        self, token_hash: str, user_id: int, expires_at: str
    ) -> None:
        async with self.connect() as db:
            await db.execute(
                "DELETE FROM auth_tokens WHERE expires_at <= ?", (utc_now(),)
            )
            await db.execute(
                "INSERT INTO auth_tokens (token_hash,user_id,created_at,expires_at) VALUES (?,?,?,?)",
                (token_hash, user_id, utc_now(), expires_at),
            )
            await db.commit()

    async def get_user_for_token(self, token_hash: str) -> dict | None:
        async with self.connect() as db:
            row = await (
                await db.execute(
                    """SELECT users.id, users.username FROM auth_tokens
                       JOIN users ON users.id=auth_tokens.user_id
                       WHERE auth_tokens.token_hash=? AND auth_tokens.expires_at>?""",
                    (token_hash, utc_now()),
                )
            ).fetchone()
            return dict(row) if row else None

    async def delete_token(self, token_hash: str) -> None:
        async with self.connect() as db:
            await db.execute(
                "DELETE FROM auth_tokens WHERE token_hash=?", (token_hash,)
            )
            await db.commit()

    async def change_password(self, user_id: int, password_hash: str) -> None:
        async with self.connect() as db:
            await db.execute("BEGIN IMMEDIATE")
            await db.execute(
                "UPDATE users SET password_hash=? WHERE id=?", (password_hash, user_id)
            )
            # Password changes revoke every existing session, including the caller.
            await db.execute("DELETE FROM auth_tokens WHERE user_id=?", (user_id,))
            await db.commit()

    async def insert_build(
        self,
        build_id: str,
        profile_source: str,
        preset_name: str | None,
        output_plugin: str | None,
        max_pending: int = 20,
    ) -> None:
        async with self.connect() as db:
            await db.execute("BEGIN IMMEDIATE")
            row = await (
                await db.execute(
                    "SELECT COUNT(*) AS count FROM builds WHERE status IN ('queued', 'building')"
                )
            ).fetchone()
            if row["count"] >= max_pending:
                raise QueueFull("build queue is full")
            await db.execute(
                """INSERT INTO builds
                   (id,status,message,profile_source,preset_name,output_plugin,created_at)
                   VALUES (?, 'queued', 'Waiting for build worker', ?, ?, ?, ?)""",
                (build_id, profile_source, preset_name, output_plugin, utc_now()),
            )
            await db.commit()

    async def pending_builds(self) -> int:
        async with self.connect() as db:
            row = await (
                await db.execute(
                    "SELECT COUNT(*) AS count FROM builds WHERE status IN ('queued', 'building')"
                )
            ).fetchone()
            return row["count"]

    async def expired_builds(self, cutoff: str) -> list[str]:
        async with self.connect() as db:
            rows = await (
                await db.execute(
                    """SELECT id FROM builds WHERE status IN ('succeeded', 'failed', 'cancelled')
                   AND finished_at < ? ORDER BY finished_at LIMIT 100""",
                    (cutoff,),
                )
            ).fetchall()
            return [row["id"] for row in rows]

    async def delete_expired_build(self, build_id: str, cutoff: str) -> None:
        async with self.connect() as db:
            await db.execute(
                """DELETE FROM builds WHERE id=? AND finished_at < ?
                   AND status IN ('succeeded', 'failed', 'cancelled')""",
                (build_id, cutoff),
            )
            await db.commit()

    async def get_build(self, build_id: str) -> dict | None:
        async with self.connect() as db:
            row = await (
                await db.execute("SELECT * FROM builds WHERE id=?", (build_id,))
            ).fetchone()
            return dict(row) if row else None

    async def list_builds(self, limit: int = 30) -> list[dict]:
        async with self.connect() as db:
            cursor = await db.execute(
                "SELECT * FROM builds ORDER BY created_at DESC, rowid DESC LIMIT ?",
                (limit,),
            )
            return [dict(row) for row in await cursor.fetchall()]

    async def claim_oldest(self) -> dict | None:
        async with self.connect() as db:
            await db.execute("BEGIN IMMEDIATE")
            row = await (
                await db.execute(
                    "SELECT * FROM builds WHERE status='queued' ORDER BY created_at, rowid LIMIT 1"
                )
            ).fetchone()
            if row is None:
                await db.commit()
                return None
            started = utc_now()
            await db.execute(
                """UPDATE builds SET status='building',
                   message='Preparing build workspace', started_at=?, finished_at=NULL,
                   exit_code=NULL, output_count=NULL WHERE id=? AND status='queued'""",
                (started, row["id"]),
            )
            await db.commit()
            result = dict(row)
            result.update(
                status="building",
                message="Preparing build workspace",
                started_at=started,
            )
            return result

    async def cancel(self, build_id: str) -> bool:
        async with self.connect() as db:
            cursor = await db.execute(
                """UPDATE builds SET status='cancelled', message='Build cancelled',
                   finished_at=? WHERE id=? AND status IN ('queued', 'building')""",
                (utc_now(), build_id),
            )
            await db.commit()
            return cursor.rowcount > 0

    async def set_message(self, build_id: str, message: str) -> None:
        async with self.connect() as db:
            await db.execute(
                "UPDATE builds SET message=? WHERE id=? AND status='building'",
                (message, build_id),
            )
            await db.commit()

    async def succeed(self, build_id: str, output_count: int) -> None:
        async with self.connect() as db:
            await db.execute(
                """UPDATE builds SET status='succeeded', message='Build completed',
                   output_count=?, exit_code=0, finished_at=?
                   WHERE id=? AND status='building'""",
                (output_count, utc_now(), build_id),
            )
            await db.commit()

    async def fail(self, build_id: str, message: str, exit_code: int | None) -> None:
        async with self.connect() as db:
            await db.execute(
                """UPDATE builds SET status='failed', message=?, exit_code=?,
                   finished_at=? WHERE id=? AND status='building'""",
                (message, exit_code, utc_now(), build_id),
            )
            await db.commit()
