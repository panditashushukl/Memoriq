from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, Depends, Request, Response
from pymongo.asynchronous.database import AsyncDatabase
from pymongo.errors import DuplicateKeyError

from app.api.v1.auth import format_user, get_client_ip, issue_session_tokens
from app.core.config import Settings, get_settings
from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.errors import AppError, ConflictError, UnauthorizedError
from app.core.password_policy import validate_password_strength
from app.core.rate_limit import auth_rate_limiter
from app.core.security import hash_password, utc_now, verify_password_and_update
from app.schemas.auth import (
    AuthResponse,
    UpdateEmailRequest,
    UpdatePasswordRequest,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/users", tags=["users"])


@router.patch("/me/email", response_model=AuthResponse)
async def update_my_email(
    payload: UpdateEmailRequest,
    request: Request,
    response: Response,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncDatabase[dict[str, Any]] = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AuthResponse:
    uid = current_user["_id"]
    client_ip = get_client_ip(request)
    await auth_rate_limiter.hit(
        f"email_update:{uid}:{client_ip}",
        max_requests=settings.auth_rate_limit_per_minute,
        window_seconds=60.0,
    )

    user_doc = await db.users.find_one({"_id": uid})
    if user_doc is None:
        raise UnauthorizedError("Account no longer exists.")

    valid, _ = verify_password_and_update(
        payload.current_password,
        user_doc.get("password_hash", ""),
        settings.password_pepper,
    )
    if not valid:
        raise UnauthorizedError("Current password is incorrect.", code="WRONG_CURRENT_PASSWORD")

    new_email = str(payload.new_email).lower()
    if new_email == user_doc["email"].lower():
        raise AppError("Please enter a different email address.", status_code=400, code="SAME_EMAIL")

    existing = await db.users.find_one({"email": new_email, "_id": {"$ne": uid}}, {"_id": 1})
    if existing is not None:
        raise ConflictError("That email address is already in use.")

    try:
        await db.users.update_one(
            {"_id": uid},
            {
                "$set": {"email": new_email, "updated_at": utc_now()},
                "$inc": {"token_version": 1},
            },
        )
    except DuplicateKeyError as exc:
        raise ConflictError("That email address is already in use.") from exc

    # Revoke all prior refresh tokens and issue a fresh session token for the active device
    await db.refresh_tokens.update_many({"user_id": uid}, {"$set": {"revoked": True}})

    updated = await db.users.find_one({"_id": uid}, {"password_hash": 0})
    assert updated is not None
    await issue_session_tokens(db, response, updated, settings)
    logger.info("User updated email address", extra={"user_id": str(uid)})
    return AuthResponse(user=format_user(updated))


@router.patch("/me/password", response_model=AuthResponse)
async def update_my_password(
    payload: UpdatePasswordRequest,
    request: Request,
    response: Response,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncDatabase[dict[str, Any]] = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AuthResponse:
    uid = current_user["_id"]
    client_ip = get_client_ip(request)
    await auth_rate_limiter.hit(
        f"pw_update:{uid}:{client_ip}",
        max_requests=settings.auth_rate_limit_per_minute,
        window_seconds=60.0,
    )

    user_doc = await db.users.find_one({"_id": uid})
    if user_doc is None:
        raise UnauthorizedError("Account no longer exists.")

    valid, _ = verify_password_and_update(
        payload.current_password,
        user_doc.get("password_hash", ""),
        settings.password_pepper,
    )
    if not valid:
        raise UnauthorizedError("Current password is incorrect.", code="WRONG_CURRENT_PASSWORD")

    violations = validate_password_strength(
        payload.new_password,
        name=user_doc.get("name"),
        email=user_doc.get("email"),
    )
    if violations:
        raise AppError(violations[0], status_code=422, code="WEAK_PASSWORD")

    new_hash = hash_password(payload.new_password, settings.password_pepper)
    await db.users.update_one(
        {"_id": uid},
        {
            "$set": {
                "password_hash": new_hash,
                "failed_login_attempts": 0,
                "locked_until": None,
                "updated_at": utc_now(),
            },
            "$inc": {"token_version": 1},
        },
    )
    await db.refresh_tokens.update_many({"user_id": uid}, {"$set": {"revoked": True}})

    updated = await db.users.find_one({"_id": uid}, {"password_hash": 0})
    assert updated is not None
    await issue_session_tokens(db, response, updated, settings)
    logger.info("User updated password", extra={"user_id": str(uid)})
    return AuthResponse(user=format_user(updated))
