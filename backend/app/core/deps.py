from __future__ import annotations

from typing import Any

import jwt
from bson import ObjectId
from bson.errors import InvalidId
from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pymongo.asynchronous.database import AsyncDatabase

from app.core.config import Settings, get_settings
from app.core.database import get_db
from app.core.errors import AppError, ForbiddenError, UnauthorizedError
from app.core.logging import user_id_var
from app.core.security import decode_jwt_token

bearer_scheme = HTTPBearer(auto_error=False)


def parse_object_id(value: str, field_name: str = "id") -> ObjectId:
    try:
        return ObjectId(value)
    except (InvalidId, TypeError) as exc:
        raise AppError(
            message=f"Invalid {field_name}.",
            status_code=400,
            code="INVALID_ID",
        ) from exc


async def get_current_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: AsyncDatabase[dict[str, Any]] = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    raw_token = request.cookies.get(settings.access_cookie_name)
    if not raw_token and credentials is not None and credentials.scheme.lower() == "bearer":
        raw_token = credentials.credentials
    if not raw_token:
        raise UnauthorizedError("Please sign in to continue.")
    try:
        payload = decode_jwt_token(raw_token, settings, expected_type="access")
    except jwt.ExpiredSignatureError as exc:
        raise UnauthorizedError("Your session has expired. Please sign in again.", code="TOKEN_EXPIRED") from exc
    except jwt.InvalidTokenError as exc:
        raise UnauthorizedError("Invalid authentication token.", code="INVALID_TOKEN") from exc

    user_id = parse_object_id(str(payload["sub"]), "user_id")
    # Strict defense-in-depth projection: never load password_hash into request user object
    user = await db.users.find_one({"_id": user_id}, {"password_hash": 0})
    if user is None:
        raise UnauthorizedError("Account no longer exists.", code="USER_NOT_FOUND")
    if not user.get("is_active", True):
        raise UnauthorizedError("This account is disabled.", code="ACCOUNT_DISABLED")

    # Immediately invalidate JWTs issued before email/password changes or security resets
    token_tv = payload.get("tv")
    current_tv = int(user.get("token_version", 0))
    if token_tv is None or int(token_tv) != current_tv:
        raise UnauthorizedError("Your session is no longer valid. Please sign in again.", code="TOKEN_REVOKED")

    user_id_var.set(str(user["_id"]))
    return user


async def require_admin(
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncDatabase[dict[str, Any]] = Depends(get_db),
) -> dict[str, Any]:
    """Verify live in MongoDB that the authenticated caller has active admin privileges."""
    live_admin = await db.users.find_one(
        {"_id": current_user["_id"]},
        {"role": 1, "is_active": 1, "token_version": 1},
    )
    if (
        live_admin is None
        or not live_admin.get("is_active", True)
        or live_admin.get("role") != "admin"
    ):
        raise ForbiddenError("Administrator access is required.")
    return current_user
