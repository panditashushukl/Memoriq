from __future__ import annotations

import contextlib
import hashlib
import hmac
import secrets
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

import bcrypt
import jwt
from argon2.low_level import Type as Argon2Type
from pwdlib import PasswordHash
from pwdlib.hashers.argon2 import Argon2Hasher

from app.core.config import ALLOWED_JWT_ALGORITHMS, Settings

TokenType = Literal["access", "refresh"]

# OWASP-recommended Argon2id baseline: >= 19 MiB memory, >= 2 iterations, 1 thread, 16B salt, 32B hash
_ARGON2_HASHER = PasswordHash(
    (
        Argon2Hasher(
            time_cost=2,
            memory_cost=19456,
            parallelism=1,
            hash_len=32,
            salt_len=16,
            type=Argon2Type.ID,
        ),
    )
)

# Pre-computed dummy Argon2id hash used to equalize timing when email lookup misses
_DUMMY_ARGON2_HASH = _ARGON2_HASHER.hash(secrets.token_urlsafe(24))


def utc_now() -> datetime:
    return datetime.now(UTC)


def ensure_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def _apply_pepper(password: str, pepper: str = "") -> str:
    if not pepper:
        return password
    return hmac.new(
        pepper.encode("utf-8"),
        password.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def hash_password(password: str, pepper: str = "") -> str:
    """Hash a password using Argon2id with optional HMAC-SHA256 server pepper."""
    prepared = _apply_pepper(password, pepper)
    return _ARGON2_HASHER.hash(prepared)


def verify_password(password: str, password_hash: str, pepper: str = "") -> bool:
    """Verify a password against an Argon2id (or legacy bcrypt) hash in constant time."""
    ok, _ = verify_password_and_update(password, password_hash, pepper)
    return ok


def verify_password_and_update(
    password: str,
    password_hash: str,
    pepper: str = "",
) -> tuple[bool, str | None]:
    """Verify password and return (is_valid, upgraded_hash_if_needed).

    Transparently upgrades older Argon2id parameter sets or legacy bcrypt hashes
    to the current Argon2id + pepper configuration on successful login.
    """
    if not password_hash:
        return False, None

    if password_hash.startswith("$argon2"):
        prepared = _apply_pepper(password, pepper)
        with contextlib.suppress(Exception):
            valid, updated_hash = _ARGON2_HASHER.verify_and_update(prepared, password_hash)
            if valid:
                return True, updated_hash
        # If pepper was just enabled/rotated, also check unpeppered Argon2id so migration is smooth
        if pepper:
            with contextlib.suppress(Exception):
                valid, _ = _ARGON2_HASHER.verify_and_update(password, password_hash)
                if valid:
                    return True, hash_password(password, pepper)
        return False, None

    if password_hash.startswith(("$2a$", "$2b$", "$2y$")):
        try:
            if bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("utf-8")):
                return True, hash_password(password, pepper)
        except ValueError:
            return False, None
        return False, None

    return False, None


def dummy_verify_password(password: str, pepper: str = "") -> None:
    """Execute a constant-cost Argon2id verify when user email does not exist."""
    prepared = _apply_pepper(password, pepper)
    with contextlib.suppress(Exception):
        _ARGON2_HASHER.verify(prepared, _DUMMY_ARGON2_HASH)


def hash_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def generate_opaque_token(nbytes: int = 32) -> str:
    return secrets.token_urlsafe(nbytes)


def create_jwt_token(
    subject: str,
    token_type: TokenType,
    settings: Settings,
    expires_delta: timedelta | None = None,
    token_version: int = 0,
    extra_claims: dict[str, Any] | None = None,
) -> tuple[str, datetime]:
    now = utc_now()
    if expires_delta is None:
        expires_delta = (
            timedelta(minutes=settings.access_token_expire_minutes)
            if token_type == "access"
            else timedelta(days=settings.refresh_token_expire_days)
        )
    exp = now + expires_delta
    payload: dict[str, Any] = {
        "sub": subject,
        "type": token_type,
        "tv": int(token_version),
        "iat": int(now.timestamp()),
        "exp": int(exp.timestamp()),
        "jti": secrets.token_hex(12),
    }
    if extra_claims:
        payload.update(extra_claims)
    alg = settings.jwt_algorithm.upper()
    if alg not in ALLOWED_JWT_ALGORITHMS:
        raise ValueError(f"Unsupported JWT algorithm: {alg}")
    token = jwt.encode(payload, settings.jwt_secret_key, algorithm=alg)
    return token, exp


def decode_jwt_token(token: str, settings: Settings, expected_type: TokenType) -> dict[str, Any]:
    alg = settings.jwt_algorithm.upper()
    if alg not in ALLOWED_JWT_ALGORITHMS:
        raise jwt.InvalidAlgorithmError("JWT algorithm not allowed")
    payload = jwt.decode(
        token,
        settings.jwt_secret_key,
        algorithms=[alg],
        options={"require": ["exp", "iat", "sub", "type"]},
    )
    if payload.get("type") != expected_type:
        raise jwt.InvalidTokenError(f"Expected {expected_type} token")
    if not payload.get("sub"):
        raise jwt.InvalidTokenError("Missing subject claim")
    return payload
