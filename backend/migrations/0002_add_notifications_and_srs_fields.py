"""Migration 0002: Add notifications, AI background jobs, and SRS interval fields."""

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
    # Notifications
    await db.notifications.create_index(
        [("user_id", ASCENDING), ("is_read", ASCENDING), ("created_at", DESCENDING)],
        name="idx_notifications_user_read_created",
    )
    await db.notifications.create_index(
        [("user_id", ASCENDING), ("created_at", DESCENDING)],
        name="idx_notifications_user_created",
    )

    # Background AI generation jobs
    await db.ai_jobs.create_index(
        [("user_id", ASCENDING), ("created_at", DESCENDING)],
        name="idx_ai_jobs_user_created",
    )
    await db.ai_jobs.create_index(
        [("user_id", ASCENDING), ("status", ASCENDING)],
        name="idx_ai_jobs_user_status",
    )

    # Backfill srs.last_interval_seconds for existing questions
    await db.questions.update_many(
        {"srs.last_interval_seconds": {"$exists": False}},
        {"$set": {"srs.last_interval_seconds": None}},
    )

    # Backfill cursor on existing revision_sessions
    await db.revision_sessions.update_many(
        {"cursor": {"$exists": False}},
        {"$set": {"cursor": 0}},
    )


async def down(db: AsyncDatabase[dict[str, Any]]) -> None:
    await _safe_drop_index(db.notifications, "idx_notifications_user_read_created")
    await _safe_drop_index(db.notifications, "idx_notifications_user_created")
    await _safe_drop_index(db.ai_jobs, "idx_ai_jobs_user_created")
    await _safe_drop_index(db.ai_jobs, "idx_ai_jobs_user_status")
    await db.questions.update_many({}, {"$unset": {"srs.last_interval_seconds": ""}})
    await db.revision_sessions.update_many({}, {"$unset": {"cursor": ""}})
