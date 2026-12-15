from __future__ import annotations

import asyncio
import hashlib
import hmac
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException, Request, status

from .database import Database

_SCRYPT_N = 2**14
_SCRYPT_R = 8
_SCRYPT_P = 1


def normalize_username(username: str) -> str:
    value = username.strip()
    if not 3 <= len(value) <= 64:
        raise ValueError("username must be between 3 and 64 characters")
    if any(ord(character) < 33 or ord(character) > 126 for character in value):
        raise ValueError("username may only contain visible ASCII characters")
    return value


def validate_password(password: str) -> None:
    if len(password) < 12:
        raise ValueError("password must be at least 12 characters")
    if len(password) > 1024:
        raise ValueError("password is too long")


def hash_password(password: str) -> str:
    validate_password(password)
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(
        password.encode("utf-8"), salt=salt, n=_SCRYPT_N, r=_SCRYPT_R, p=_SCRYPT_P
    )
    return f"scrypt${_SCRYPT_N}${_SCRYPT_R}${_SCRYPT_P}${salt.hex()}${digest.hex()}"


def verify_password(password: str, encoded: str) -> bool:
    try:
        algorithm, n, r, p, salt, expected = encoded.split("$")
        if algorithm != "scrypt":
            return False
        actual = hashlib.scrypt(
            password.encode("utf-8"),
            salt=bytes.fromhex(salt),
            n=int(n),
            r=int(r),
            p=int(p),
        )
        return hmac.compare_digest(actual, bytes.fromhex(expected))
    except (ValueError, TypeError):
        return False


async def bootstrap_user(
    database: Database, username: str, password: str | None
) -> bool:
    if await database.has_users():
        return False
    generated = not password
    password = password or secrets.token_urlsafe(32)
    try:
        username = normalize_username(username)
        password_hash = await asyncio.to_thread(hash_password, password)
    except ValueError as exc:
        raise RuntimeError(f"invalid initial user: {exc}") from exc
    created = await database.ensure_initial_user(username, password_hash)
    if created and generated:
        # Docker captures stdout; the service logger also writes to /data/logs.
        print(f"Initial password for {username}: {password}", flush=True)
    return created


def token_digest(token: str) -> str:
    # Generated tokens are ASCII, but an Authorization header is untrusted input.
    # Hash arbitrary Unicode instead of turning a malformed bearer token into a 500.
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def utc_expiry(hours: int) -> str:
    return (
        (datetime.now(timezone.utc) + timedelta(hours=hours))
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z")
    )


_DUMMY_PASSWORD_HASH = hash_password("invalid-password-value")


async def verify_credentials(
    database: Database, username: str, password: str
) -> dict | None:
    user = await database.get_user(username.strip())
    # Run scrypt outside the event loop. Use a dummy hash to reduce username probing.
    encoded = user["password_hash"] if user else _DUMMY_PASSWORD_HASH
    valid = await asyncio.to_thread(verify_password, password, encoded)
    return user if user and valid else None


@dataclass(frozen=True)
class AuthenticatedUser:
    id: int
    username: str
    token_hash: str


async def authenticated_user(request: Request) -> AuthenticatedUser:
    authorization = request.headers.get("Authorization", "")
    scheme, separator, token = authorization.partition(" ")
    if not separator or scheme.lower() != "bearer" or not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="authentication required",
            headers={"WWW-Authenticate": "Bearer"},
        )
    user = await request.app.state.database.get_user_for_token(token_digest(token))
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="invalid or expired bearer token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return AuthenticatedUser(user["id"], user["username"], token_digest(token))
