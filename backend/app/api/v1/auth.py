from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any
from urllib.parse import quote
from uuid import uuid4

import jwt
from bson import ObjectId
from fastapi import APIRouter, Depends, Request, Response, status
from fastapi.responses import JSONResponse
from pymongo.asynchronous.database import AsyncDatabase
from pymongo.errors import DuplicateKeyError

from app.core.config import Settings, get_settings
from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.errors import AppError, ConflictError, UnauthorizedError
from app.core.logging import request_id_var, user_id_var
from app.core.password_policy import validate_password_strength
from app.core.rate_limit import auth_rate_limiter
from app.core.security import (
    create_jwt_token,
    decode_jwt_token,
    dummy_verify_password,
    ensure_utc,
    generate_opaque_token,
    hash_password,
    hash_token,
    utc_now,
    verify_password_and_update,
)
from app.schemas.auth import (
    AuthResponse,
    ForgotPasswordRequest,
    ForgotPasswordResponse,
    LoginRequest,
    ResetPasswordRequest,
    SignupRequest,
    TokenPairResponse,
    UserOut,
    UserPreferences,
    UserUpdateRequest,
)
from app.schemas.common import MessageResponse
from app.services.email_service import EmailSenderProtocol

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/auth", tags=["auth"])


def get_client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()[:64]
    return request.client.host if request.client else "unknown"


def format_user(doc: dict[str, Any]) -> UserOut:
    prefs = doc.get("preferences") or {}
    role = doc.get("role", "user")
    if role not in ("user", "admin"):
        role = "user"
    return UserOut(
        id=str(doc["_id"]),
        name=doc["name"],
        email=doc["email"],
        role=role,
        preferences=UserPreferences(
            theme=prefs.get("theme", "system"),
            reduced_motion=bool(prefs.get("reduced_motion", False)),
        ),
        created_at=ensure_utc(doc["created_at"]) or utc_now(),
    )


def set_access_cookie(
    response: Response,
    access_token: str,
    expires_at: Any,
    settings: Settings,
) -> None:
    response.set_cookie(
        key=settings.access_cookie_name,
        value=access_token,
        max_age=settings.access_token_expire_minutes * 60,
        expires=ensure_utc(expires_at),
        httponly=True,
        secure=settings.effective_cookie_secure,
        samesite="lax",
        path="/",
    )


def set_refresh_cookie(
    response: Response,
    refresh_token: str,
    expires_at: Any,
    settings: Settings,
) -> None:
    max_age = settings.refresh_token_expire_days * 86_400
    response.set_cookie(
        key=settings.refresh_cookie_name,
        value=refresh_token,
        max_age=max_age,
        expires=ensure_utc(expires_at),
        httponly=True,
        secure=settings.effective_cookie_secure,
        samesite="lax",
        path="/api/v1/auth",
    )


def clear_auth_cookies(response: Response, settings: Settings) -> None:
    response.delete_cookie(
        key=settings.access_cookie_name,
        path="/",
        httponly=True,
        secure=settings.effective_cookie_secure,
        samesite="lax",
    )
    response.delete_cookie(
        key=settings.refresh_cookie_name,
        path="/api/v1/auth",
        httponly=True,
        secure=settings.effective_cookie_secure,
        samesite="lax",
    )


def _unauthorized_clear_cookies(
    message: str,
    code: str,
    settings: Settings,
) -> JSONResponse:
    err_response = JSONResponse(
        status_code=status.HTTP_401_UNAUTHORIZED,
        content={
            "error": {
                "code": code,
                "message": message,
                "request_id": request_id_var.get(),
            }
        },
    )
    clear_auth_cookies(err_response, settings)
    return err_response


async def issue_session_tokens(
    db: AsyncDatabase[dict[str, Any]],
    response: Response,
    user_doc: dict[str, Any],
    settings: Settings,
    *,
    family_id: str | None = None,
) -> tuple[str, str]:
    user_id: ObjectId = user_doc["_id"]
    token_version = int(user_doc.get("token_version", 0))
    fam = family_id or uuid4().hex

    access_token, access_exp = create_jwt_token(
        str(user_id),
        "access",
        settings,
        token_version=token_version,
    )
    refresh_token, refresh_exp = create_jwt_token(
        str(user_id),
        "refresh",
        settings,
        token_version=token_version,
        extra_claims={"fam": fam},
    )
    refresh_hash = hash_token(refresh_token)
    now = utc_now()
    inserted = await db.refresh_tokens.insert_one(
        {
            "user_id": user_id,
            "family_id": fam,
            "token_hash": refresh_hash,
            "expires_at": refresh_exp,
            "revoked": False,
            "replaced_by_hash": None,
            "created_at": now,
        }
    )
    # Keep active refresh session reference mapped on the user document (never raw token/hash)
    await db.users.update_one(
        {"_id": user_id},
        {
            "$set": {
                "active_refresh_token_id": inserted.inserted_id,
                "active_refresh_family_id": fam,
                "refresh_token_updated_at": now,
                "updated_at": now,
            }
        },
    )
    set_access_cookie(response, access_token, access_exp, settings)
    set_refresh_cookie(response, refresh_token, refresh_exp, settings)
    return access_token, refresh_hash


@router.post("/signup", response_model=AuthResponse, status_code=status.HTTP_201_CREATED)
async def signup(
    payload: SignupRequest,
    request: Request,
    response: Response,
    db: AsyncDatabase[dict[str, Any]] = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AuthResponse:
    client_ip = get_client_ip(request)
    await auth_rate_limiter.hit(
        f"signup:ip:{client_ip}",
        max_requests=settings.auth_rate_limit_per_minute,
        window_seconds=60.0,
    )

    now = utc_now()
    user_doc: dict[str, Any] = {
        "name": payload.name,
        "email": str(payload.email).lower(),
        "password_hash": hash_password(payload.password, settings.password_pepper),
        "role": "user",  # Never trust client input for role
        "is_active": True,
        "token_version": 0,
        "failed_login_attempts": 0,
        "locked_until": None,
        "active_refresh_token_id": None,
        "active_refresh_family_id": None,
        "refresh_token_updated_at": None,
        "preferences": {"theme": "system", "reduced_motion": False},
        "created_at": now,
        "updated_at": now,
    }
    try:
        res = await db.users.insert_one(user_doc)
    except DuplicateKeyError as exc:
        raise ConflictError("An account with this email already exists.") from exc

    user_doc["_id"] = res.inserted_id
    user_id_var.set(str(res.inserted_id))
    await issue_session_tokens(db, response, user_doc, settings)
    logger.info("User signed up", extra={"event_name": "user_signup"})
    return AuthResponse(user=format_user(user_doc))


@router.post("/login", response_model=AuthResponse)
async def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: AsyncDatabase[dict[str, Any]] = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AuthResponse:
    client_ip = get_client_ip(request)
    email = str(payload.email).lower()

    # Rate limit by both IP and email identifier
    await auth_rate_limiter.hit(
        f"login:ip:{client_ip}",
        max_requests=settings.auth_rate_limit_per_minute,
        window_seconds=60.0,
    )
    await auth_rate_limiter.hit(
        f"login:email:{email}",
        max_requests=settings.auth_rate_limit_per_minute,
        window_seconds=60.0,
    )

    now = utc_now()
    user_doc = await db.users.find_one({"email": email})
    if user_doc is None:
        # Constant-time mitigation so missing emails match existing account timing
        dummy_verify_password(payload.password, settings.password_pepper)
        logger.warning("Failed login attempt", extra={"reason": "unknown_account"})
        raise UnauthorizedError("Invalid email or password.", code="INVALID_CREDENTIALS")

    locked_until = ensure_utc(user_doc.get("locked_until"))
    if locked_until and locked_until > now:
        dummy_verify_password(payload.password, settings.password_pepper)
        logger.warning(
            "Login blocked due to temporary lockout",
            extra={"user_id": str(user_doc["_id"])},
        )
        raise UnauthorizedError("Invalid email or password.", code="INVALID_CREDENTIALS")

    if not user_doc.get("is_active", True):
        dummy_verify_password(payload.password, settings.password_pepper)
        raise UnauthorizedError("Invalid email or password.", code="INVALID_CREDENTIALS")

    valid, upgraded_hash = verify_password_and_update(
        payload.password,
        user_doc.get("password_hash", ""),
        settings.password_pepper,
    )
    if not valid:
        failed_attempts = int(user_doc.get("failed_login_attempts", 0)) + 1
        updates: dict[str, Any] = {
            "failed_login_attempts": failed_attempts,
            "updated_at": now,
        }
        if failed_attempts >= settings.login_max_failed_attempts:
            updates["locked_until"] = now + timedelta(minutes=settings.login_lockout_minutes)
            logger.warning(
                "Account temporarily locked after repeated failures",
                extra={"user_id": str(user_doc["_id"]), "failed_attempts": failed_attempts},
            )
        await db.users.update_one({"_id": user_doc["_id"]}, {"$set": updates})
        raise UnauthorizedError("Invalid email or password.", code="INVALID_CREDENTIALS")

    # Reset failed attempts and transparently upgrade hash if needed
    success_updates: dict[str, Any] = {
        "failed_login_attempts": 0,
        "locked_until": None,
        "updated_at": now,
    }
    if upgraded_hash:
        success_updates["password_hash"] = upgraded_hash
        logger.info("Upgraded password hash to current Argon2id parameters", extra={"user_id": str(user_doc["_id"])})
    await db.users.update_one({"_id": user_doc["_id"]}, {"$set": success_updates})

    user_id_var.set(str(user_doc["_id"]))
    await issue_session_tokens(db, response, user_doc, settings)
    return AuthResponse(user=format_user(user_doc))


@router.post("/refresh", response_model=TokenPairResponse)
async def refresh_tokens(
    request: Request,
    response: Response,
    db: AsyncDatabase[dict[str, Any]] = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> TokenPairResponse | JSONResponse:
    raw_refresh = request.cookies.get(settings.refresh_cookie_name)
    if not raw_refresh:
        return _unauthorized_clear_cookies(
            "Please sign in to continue.",
            "REFRESH_MISSING",
            settings,
        )

    try:
        claims = decode_jwt_token(raw_refresh, settings, expected_type="refresh")
    except jwt.ExpiredSignatureError:
        return _unauthorized_clear_cookies(
            "Your session has expired. Please sign in again.",
            "REFRESH_EXPIRED",
            settings,
        )
    except jwt.InvalidTokenError:
        return _unauthorized_clear_cookies(
            "Invalid session. Please sign in again.",
            "INVALID_REFRESH",
            settings,
        )

    token_hash = hash_token(raw_refresh)
    stored = await db.refresh_tokens.find_one({"token_hash": token_hash})
    if stored is None:
        return _unauthorized_clear_cookies(
            "Session not found. Please sign in again.",
            "REFRESH_REVOKED",
            settings,
        )

    family_id = str(stored.get("family_id") or claims.get("fam") or "legacy")
    if stored.get("revoked"):
        # Token-family reuse detection: revoke the ENTIRE family immediately!
        await db.refresh_tokens.update_many(
            {"user_id": stored["user_id"], "family_id": family_id},
            {"$set": {"revoked": True}},
        )
        await db.users.update_one(
            {"_id": stored["user_id"], "active_refresh_family_id": family_id},
            {
                "$set": {
                    "active_refresh_token_id": None,
                    "active_refresh_family_id": None,
                    "refresh_token_updated_at": None,
                    "updated_at": utc_now(),
                }
            },
        )
        logger.warning(
            "Refresh token reuse detected — revoked session family",
            extra={"user_id": str(stored["user_id"]), "family_id": family_id},
        )
        return _unauthorized_clear_cookies(
            "Your session was revoked for security. Please sign in again.",
            "REFRESH_REUSE_DETECTED",
            settings,
        )

    user_id = ObjectId(str(claims["sub"]))
    user_doc = await db.users.find_one({"_id": user_id}, {"password_hash": 0})
    if user_doc is None or not user_doc.get("is_active", True):
        return _unauthorized_clear_cookies(
            "Account is unavailable.",
            "USER_NOT_FOUND",
            settings,
        )

    if int(claims.get("tv", -1)) != int(user_doc.get("token_version", 0)):
        await db.refresh_tokens.update_one({"_id": stored["_id"]}, {"$set": {"revoked": True}})
        await db.users.update_one(
            {"_id": user_id, "active_refresh_token_id": stored["_id"]},
            {
                "$set": {
                    "active_refresh_token_id": None,
                    "active_refresh_family_id": None,
                    "refresh_token_updated_at": None,
                    "updated_at": utc_now(),
                }
            },
        )
        return _unauthorized_clear_cookies(
            "Your session is no longer valid. Please sign in again.",
            "TOKEN_REVOKED",
            settings,
        )

    _, new_hash = await issue_session_tokens(
        db,
        response,
        user_doc,
        settings,
        family_id=family_id,
    )
    await db.refresh_tokens.update_one(
        {"_id": stored["_id"]},
        {"$set": {"revoked": True, "replaced_by_hash": new_hash}},
    )
    return TokenPairResponse(authenticated=True, user=format_user(user_doc))


@router.post("/logout", response_model=MessageResponse)
async def logout(
    request: Request,
    response: Response,
    db: AsyncDatabase[dict[str, Any]] = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> MessageResponse:
    raw_refresh = request.cookies.get(settings.refresh_cookie_name)
    if raw_refresh:
        token_hash = hash_token(raw_refresh)
        stored = await db.refresh_tokens.find_one({"token_hash": token_hash}, {"family_id": 1, "user_id": 1})
        if stored and stored.get("family_id"):
            await db.refresh_tokens.update_many(
                {"user_id": stored["user_id"], "family_id": stored["family_id"]},
                {"$set": {"revoked": True}},
            )
            await db.users.update_one(
                {"_id": stored["user_id"], "active_refresh_family_id": stored["family_id"]},
                {
                    "$set": {
                        "active_refresh_token_id": None,
                        "active_refresh_family_id": None,
                        "refresh_token_updated_at": None,
                        "updated_at": utc_now(),
                    }
                },
            )
        else:
            await db.refresh_tokens.update_one(
                {"token_hash": token_hash},
                {"$set": {"revoked": True}},
            )
            if stored:
                await db.users.update_one(
                    {"_id": stored["user_id"], "active_refresh_token_id": stored["_id"]},
                    {
                        "$set": {
                            "active_refresh_token_id": None,
                            "active_refresh_family_id": None,
                            "refresh_token_updated_at": None,
                            "updated_at": utc_now(),
                        }
                    },
                )
    clear_auth_cookies(response, settings)
    return MessageResponse(message="Signed out successfully.")


async def create_and_send_reset_link(
    db: AsyncDatabase[dict[str, Any]],
    email_sender: EmailSenderProtocol,
    settings: Settings,
    user_doc: dict[str, Any],
) -> bool:
    """Create a single-use time-limited SHA-256-hashed reset token and email the link."""
    now = utc_now()
    # Invalidate any previously issued unused reset tokens for this user
    await db.password_reset_tokens.update_many(
        {"user_id": user_doc["_id"], "used": False},
        {"$set": {"used": True}},
    )
    raw_token = generate_opaque_token(32)
    expires_minutes = max(5, int(settings.reset_token_expire_minutes))
    await db.password_reset_tokens.insert_one(
        {
            "user_id": user_doc["_id"],
            "token_hash": hash_token(raw_token),
            "used": False,
            "expires_at": now + timedelta(minutes=expires_minutes),
            "created_at": now,
        }
    )
    reset_url = f"{settings.effective_frontend_url}/reset-password?token={quote(raw_token, safe='')}"
    return await email_sender.send_password_reset_email(
        to_email=user_doc["email"],
        recipient_name=user_doc.get("name") or "",
        reset_url=reset_url,
        expires_minutes=expires_minutes,
    )


@router.post("/forgot-password", response_model=ForgotPasswordResponse)
async def forgot_password(
    payload: ForgotPasswordRequest,
    request: Request,
    db: AsyncDatabase[dict[str, Any]] = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> ForgotPasswordResponse:
    client_ip = get_client_ip(request)
    await auth_rate_limiter.hit(
        f"forgot:ip:{client_ip}",
        max_requests=settings.auth_rate_limit_per_minute,
        window_seconds=60.0,
    )
    email = str(payload.email).lower()
    user_doc = await db.users.find_one(
        {"email": email, "is_active": {"$ne": False}},
        {"_id": 1, "email": 1, "name": 1},
    )
    if user_doc is not None:
        email_sender: EmailSenderProtocol = request.app.state.email_sender
        await create_and_send_reset_link(db, email_sender, settings, user_doc)

    # Always return a generic response so email existence is never disclosed
    return ForgotPasswordResponse(
        message="If an account matches that email, a password reset link has been sent to your inbox."
    )


@router.post("/reset-password", response_model=MessageResponse)
async def reset_password(
    payload: ResetPasswordRequest,
    request: Request,
    db: AsyncDatabase[dict[str, Any]] = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> MessageResponse:
    client_ip = get_client_ip(request)
    await auth_rate_limiter.hit(
        f"reset:ip:{client_ip}",
        max_requests=settings.auth_rate_limit_per_minute,
        window_seconds=60.0,
    )
    token_doc = await db.password_reset_tokens.find_one(
        {"token_hash": hash_token(payload.token), "used": False}
    )
    if token_doc is None:
        raise AppError("Invalid or expired password reset link.", status_code=400, code="INVALID_RESET_TOKEN")
    expires_at = ensure_utc(token_doc.get("expires_at"))
    if expires_at is None or expires_at <= utc_now():
        raise AppError("This password reset link has expired. Please request a new one.", status_code=400, code="EXPIRED_RESET_TOKEN")

    user_doc = await db.users.find_one({"_id": token_doc["user_id"]}, {"name": 1, "email": 1})
    if user_doc is None:
        raise AppError("Invalid or expired password reset link.", status_code=400, code="INVALID_RESET_TOKEN")

    violations = validate_password_strength(
        payload.new_password,
        name=user_doc.get("name"),
        email=user_doc.get("email"),
    )
    if violations:
        raise AppError(violations[0], status_code=422, code="WEAK_PASSWORD")

    # Atomically consume the single-use token so concurrent replays cannot succeed
    consumed = await db.password_reset_tokens.find_one_and_update(
        {"_id": token_doc["_id"], "used": False},
        {"$set": {"used": True}},
    )
    if consumed is None:
        raise AppError("This password reset link has already been used.", status_code=400, code="INVALID_RESET_TOKEN")

    await db.users.update_one(
        {"_id": token_doc["user_id"]},
        {
            "$set": {
                "password_hash": hash_password(payload.new_password, settings.password_pepper),
                "failed_login_attempts": 0,
                "locked_until": None,
                "active_refresh_token_id": None,
                "active_refresh_family_id": None,
                "refresh_token_updated_at": None,
                "updated_at": utc_now(),
            },
            "$inc": {"token_version": 1},
        },
    )
    await db.refresh_tokens.update_many(
        {"user_id": token_doc["user_id"]},
        {"$set": {"revoked": True}},
    )
    return MessageResponse(message="Password updated successfully. Please sign in with your new password.")


@router.get("/me", response_model=UserOut)
async def get_me(current_user: dict[str, Any] = Depends(get_current_user)) -> UserOut:
    return format_user(current_user)


@router.patch("/me", response_model=UserOut)
async def update_me(
    payload: UserUpdateRequest,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncDatabase[dict[str, Any]] = Depends(get_db),
) -> UserOut:
    updates: dict[str, Any] = {"updated_at": utc_now()}
    if payload.name is not None:
        updates["name"] = payload.name
    if payload.preferences is not None:
        updates["preferences"] = payload.preferences.model_dump()

    await db.users.update_one({"_id": current_user["_id"]}, {"$set": updates})
    updated = await db.users.find_one({"_id": current_user["_id"]}, {"password_hash": 0})
    assert updated is not None
    return format_user(updated)
