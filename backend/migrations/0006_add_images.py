"""Migration 0006: Add indexes for user-scoped image metadata collection."""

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
    await db.images.create_index(
        [("user_id", ASCENDING), ("sha256", ASCENDING)],
        unique=True,
        name="uniq_images_user_sha256",
    )
    await db.images.create_index(
        [("user_id", ASCENDING), ("created_at", DESCENDING)],
        name="idx_images_user_created",
    )
    await db.questions.create_index(
        [("user_id", ASCENDING), ("image_ids", ASCENDING)],
        name="idx_questions_user_image_ids",
        sparse=True,
    )


async def down(db: AsyncDatabase[dict[str, Any]]) -> None:
    await _safe_drop_index(db.images, "uniq_images_user_sha256")
    await _safe_drop_index(db.images, "idx_images_user_created")
    await _safe_drop_index(db.questions, "idx_questions_user_image_ids")
