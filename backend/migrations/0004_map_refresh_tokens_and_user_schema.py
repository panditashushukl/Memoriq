"""Migration 0004: Map active refresh token onto users and enforce MongoDB JSON schemas."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from pymongo import ASCENDING, DESCENDING
from pymongo.asynchronous.database import AsyncDatabase
from pymongo.errors import CollectionInvalid, OperationFailure

USER_JSON_SCHEMA: dict[str, Any] = {
    "$jsonSchema": {
        "bsonType": "object",
        "required": [
            "name",
            "email",
            "password_hash",
            "role",
            "is_active",
            "token_version",
            "failed_login_attempts",
            "locked_until",
            "active_refresh_token_id",
            "active_refresh_family_id",
            "refresh_token_updated_at",
            "preferences",
            "created_at",
            "updated_at",
        ],
        "properties": {
            "name": {"bsonType": "string", "minLength": 1},
            "email": {"bsonType": "string", "minLength": 3},
            "password_hash": {"bsonType": "string", "minLength": 1},
            "role": {"enum": ["user", "admin"]},
            "is_active": {"bsonType": "bool"},
            "token_version": {"bsonType": ["int", "long"], "minimum": 0},
            "failed_login_attempts": {"bsonType": ["int", "long"], "minimum": 0},
            "locked_until": {"bsonType": ["date", "null"]},
            "active_refresh_token_id": {"bsonType": ["objectId", "null"]},
            "active_refresh_family_id": {"bsonType": ["string", "null"]},
            "refresh_token_updated_at": {"bsonType": ["date", "null"]},
            "preferences": {
                "bsonType": "object",
                "properties": {
                    "theme": {"enum": ["light", "dark", "system"]},
                    "reduced_motion": {"bsonType": "bool"},
                },
            },
            "created_at": {"bsonType": "date"},
            "updated_at": {"bsonType": "date"},
        },
    }
}

REFRESH_TOKEN_JSON_SCHEMA: dict[str, Any] = {
    "$jsonSchema": {
        "bsonType": "object",
        "required": [
            "user_id",
            "family_id",
            "token_hash",
            "expires_at",
            "revoked",
            "replaced_by_hash",
            "created_at",
        ],
        "properties": {
            "user_id": {"bsonType": "objectId"},
            "family_id": {"bsonType": "string", "minLength": 1},
            "token_hash": {"bsonType": "string", "minLength": 32},
            "expires_at": {"bsonType": "date"},
            "revoked": {"bsonType": "bool"},
            "replaced_by_hash": {"bsonType": ["string", "null"]},
            "created_at": {"bsonType": "date"},
        },
    }
}


async def _ensure_collection(db: AsyncDatabase[dict[str, Any]], name: str) -> None:
    existing = await db.list_collection_names()
    if name not in existing:
        try:
            await db.create_collection(name)
        except CollectionInvalid:
            pass


async def _safe_drop_index(collection: Any, name: str) -> None:
    try:
        await collection.drop_index(name)
    except OperationFailure:
        pass


async def up(db: AsyncDatabase[dict[str, Any]]) -> None:
    await _ensure_collection(db, "users")
    await _ensure_collection(db, "refresh_tokens")

    # Normalize legacy refresh_tokens docs missing replaced_by_hash
    await db.refresh_tokens.update_many(
        {"replaced_by_hash": {"$exists": False}},
        {"$set": {"replaced_by_hash": None}},
    )

    # Backfill active refresh token reference fields onto every user document
    now = datetime.now(UTC)
    async for user in db.users.find(
        {},
        {"_id": 1, "active_refresh_token_id": 1},
    ):
        latest_token = await db.refresh_tokens.find_one(
            {
                "user_id": user["_id"],
                "revoked": False,
                "expires_at": {"$gt": now},
            },
            sort=[("created_at", DESCENDING)],
        )
        if latest_token is not None:
            await db.users.update_one(
                {"_id": user["_id"]},
                {
                    "$set": {
                        "active_refresh_token_id": latest_token["_id"],
                        "active_refresh_family_id": str(latest_token.get("family_id") or "legacy"),
                        "refresh_token_updated_at": latest_token.get("created_at") or now,
                    }
                },
            )
        else:
            await db.users.update_one(
                {"_id": user["_id"]},
                {
                    "$set": {
                        "active_refresh_token_id": None,
                        "active_refresh_family_id": None,
                        "refresh_token_updated_at": None,
                    }
                },
            )

    # Ensure defaults for any user docs missing optional legacy fields before strict schema
    await db.users.update_many(
        {"preferences": {"$exists": False}},
        {"$set": {"preferences": {"theme": "system", "reduced_motion": False}}},
    )

    # Index mapping users -> active refresh_tokens._id
    await db.users.create_index(
        [("active_refresh_token_id", ASCENDING)],
        sparse=True,
        name="idx_users_active_refresh_token",
    )

    # Enforce MongoDB $jsonSchema validation on users and refresh_tokens
    await db.command(
        "collMod",
        "users",
        validator=USER_JSON_SCHEMA,
        validationLevel="strict",
        validationAction="error",
    )
    await db.command(
        "collMod",
        "refresh_tokens",
        validator=REFRESH_TOKEN_JSON_SCHEMA,
        validationLevel="strict",
        validationAction="error",
    )


async def down(db: AsyncDatabase[dict[str, Any]]) -> None:
    existing = await db.list_collection_names()
    if "users" in existing:
        await db.command("collMod", "users", validator={})
        await _safe_drop_index(db.users, "idx_users_active_refresh_token")
        await db.users.update_many(
            {},
            {
                "$unset": {
                    "active_refresh_token_id": "",
                    "active_refresh_family_id": "",
                    "refresh_token_updated_at": "",
                }
            },
        )
    if "refresh_tokens" in existing:
        await db.command("collMod", "refresh_tokens", validator={})
