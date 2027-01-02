"""Idempotent environment-configured admin account bootstrap run on startup."""

from __future__ import annotations

import logging
from typing import Any

from pymongo.asynchronous.database import AsyncDatabase

from app.core.config import Settings
from app.core.password_policy import validate_password_strength
from app.core.security import hash_password, utc_now, verify_password

logger = logging.getLogger(__name__)


async def bootstrap_admin_account(
    db: AsyncDatabase[dict[str, Any]],
    settings: Settings,
) -> bool:
    """Ensure the configured ADMIN_EMAIL / ADMIN_PASSWORD account exists with role='admin'.

    Never logs plaintext credentials. Fails fast in production if missing or weak.
    Returns True when an admin account is created or updated, False if skipped.
    """
    admin_email = settings.admin_email.strip().lower()
    admin_password = settings.admin_password

    if not admin_email or not admin_password:
        if settings.is_production:
            raise RuntimeError(
                "ADMIN_EMAIL and ADMIN_PASSWORD must be configured in production."
            )
        logger.info("Admin bootstrap skipped: ADMIN_EMAIL or ADMIN_PASSWORD not configured.")
        return False

    violations = validate_password_strength(
        admin_password,
        name="Admin",
        email=admin_email,
    )
    if violations:
        msg = f"Configured ADMIN_PASSWORD violates strong password policy: {'; '.join(violations)}"
        if settings.is_production:
            raise RuntimeError(msg)
        logger.warning("%s — skipping admin bootstrap in %s mode.", msg, settings.environment)
        return False

    now = utc_now()
    existing = await db.users.find_one({"email": admin_email})

    if existing is None:
        doc = {
            "name": "Administrator",
            "email": admin_email,
            "password_hash": hash_password(admin_password, settings.password_pepper),
            "role": "admin",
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
        await db.users.insert_one(doc)
        logger.info("Admin account bootstrapped", extra={"event_name": "admin_bootstrap"})
        return True

    updates: dict[str, Any] = {}
    if existing.get("role") != "admin":
        updates["role"] = "admin"
    if not existing.get("is_active", True):
        updates["is_active"] = True
    if existing.get("token_version") is None:
        updates["token_version"] = 0

    stored_hash = existing.get("password_hash", "")
    if not verify_password(admin_password, stored_hash, settings.password_pepper):
        updates["password_hash"] = hash_password(admin_password, settings.password_pepper)
        updates["token_version"] = int(existing.get("token_version", 0)) + 1
        updates["failed_login_attempts"] = 0
        updates["locked_until"] = None
        updates["active_refresh_token_id"] = None
        updates["active_refresh_family_id"] = None
        updates["refresh_token_updated_at"] = None

    if updates:
        updates["updated_at"] = now
        await db.users.update_one({"_id": existing["_id"]}, {"$set": updates})
        if "password_hash" in updates:
            await db.refresh_tokens.update_many(
                {"user_id": existing["_id"]},
                {"$set": {"revoked": True}},
            )
        logger.info("Admin account synchronized from environment", extra={"admin_email": admin_email})
        return True

    return False
