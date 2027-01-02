"""Migration 0003: Add RBAC/security user fields, admin audit logs, and refresh token families."""

from __future__ import annotations

from typing import Any

from pymongo import ASCENDING, DESCENDING
from pymongo.asynchronous.database import AsyncDatabase
from pymongo.errors import OperationFailure


async def _safe_drop_index(collection: Any, name: str) -> None:
    try:
        await collection.drop_index(name)
    except OperationFailure:
        pass


async def up(db: AsyncDatabase[dict[str, Any]]) -> None:
    # Backfill security & RBAC fields on existing user documents
    await db.users.update_many(
        {"role": {"$exists": False}},
        {"$set": {"role": "user"}},
    )
    await db.users.update_many(
        {"is_active": {"$exists": False}},
        {"$set": {"is_active": True}},
    )
    await db.users.update_many(
        {"token_version": {"$exists": False}},
        {"$set": {"token_version": 0}},
    )
    await db.users.update_many(
        {"failed_login_attempts": {"$exists": False}},
        {"$set": {"failed_login_attempts": 0}},
    )
    await db.users.update_many(
        {"locked_until": {"$exists": False}},
        {"$set": {"locked_until": None}},
    )

    # Backfill family_id on existing refresh tokens
    await db.refresh_tokens.update_many(
        {"family_id": {"$exists": False}},
        {"$set": {"family_id": "legacy"}},
    )

    # Admin & multi-tenant lookup indexes
    await db.users.create_index([("role", ASCENDING)], name="idx_users_role")
    await db.folders.create_index([("user_id", ASCENDING)], name="idx_folders_user")
    await db.questions.create_index([("user_id", ASCENDING)], name="idx_questions_user")
    await db.refresh_tokens.create_index(
        [("family_id", ASCENDING)],
        name="idx_refresh_family",
    )

    # Immutable admin audit logs
    await db.admin_audit_logs.create_index(
        [("timestamp", DESCENDING)],
        name="idx_audit_timestamp",
    )
    await db.admin_audit_logs.create_index(
        [("admin_id", ASCENDING), ("timestamp", DESCENDING)],
        name="idx_audit_admin_timestamp",
    )
    await db.admin_audit_logs.create_index(
        [("target_user_id", ASCENDING), ("timestamp", DESCENDING)],
        name="idx_audit_target_timestamp",
    )


async def down(db: AsyncDatabase[dict[str, Any]]) -> None:
    await _safe_drop_index(db.users, "idx_users_role")
    await _safe_drop_index(db.folders, "idx_folders_user")
    await _safe_drop_index(db.questions, "idx_questions_user")
    await _safe_drop_index(db.refresh_tokens, "idx_refresh_family")
    await _safe_drop_index(db.admin_audit_logs, "idx_audit_timestamp")
    await _safe_drop_index(db.admin_audit_logs, "idx_audit_admin_timestamp")
    await _safe_drop_index(db.admin_audit_logs, "idx_audit_target_timestamp")
    await db.users.update_many(
        {},
        {
            "$unset": {
                "role": "",
                "is_active": "",
                "token_version": "",
                "failed_login_attempts": "",
                "locked_until": "",
            }
        },
    )
