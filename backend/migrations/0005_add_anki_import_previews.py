"""Migration 0005: Add TTL-backed Anki import preview staging collection indexes."""

from __future__ import annotations

from typing import Any

from pymongo import ASCENDING
from pymongo.asynchronous.database import AsyncDatabase
from pymongo.errors import OperationFailure


async def _safe_drop_index(collection: Any, name: str) -> None:
    try:
        await collection.drop_index(name)
    except OperationFailure:
        pass


async def up(db: AsyncDatabase[dict[str, Any]]) -> None:
    await db.anki_import_previews.create_index(
        [("token_hash", ASCENDING)],
        unique=True,
        name="uniq_anki_preview_token",
    )
    await db.anki_import_previews.create_index(
        [("expires_at", ASCENDING)],
        expireAfterSeconds=0,
        name="ttl_anki_import_previews",
    )
    await db.anki_import_previews.create_index(
        [("user_id", ASCENDING)],
        name="idx_anki_preview_user",
    )


async def down(db: AsyncDatabase[dict[str, Any]]) -> None:
    await _safe_drop_index(db.anki_import_previews, "uniq_anki_preview_token")
    await _safe_drop_index(db.anki_import_previews, "ttl_anki_import_previews")
    await _safe_drop_index(db.anki_import_previews, "idx_anki_preview_user")
