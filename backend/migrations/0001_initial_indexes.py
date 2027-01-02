"""Migration 0001: Baseline MongoDB indexes for core Memoriq collections."""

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
    # Users
    await db.users.create_index([("email", ASCENDING)], unique=True, name="uniq_user_email")

    # Refresh tokens (TTL auto-cleanup)
    await db.refresh_tokens.create_index(
        [("token_hash", ASCENDING)], unique=True, name="uniq_refresh_token_hash"
    )
    await db.refresh_tokens.create_index(
        [("expires_at", ASCENDING)], expireAfterSeconds=0, name="ttl_refresh_tokens"
    )
    await db.refresh_tokens.create_index([("user_id", ASCENDING)], name="idx_refresh_user")

    # Password reset tokens (TTL auto-cleanup)
    await db.password_reset_tokens.create_index(
        [("token_hash", ASCENDING)], unique=True, name="uniq_reset_token_hash"
    )
    await db.password_reset_tokens.create_index(
        [("expires_at", ASCENDING)], expireAfterSeconds=0, name="ttl_reset_tokens"
    )

    # Folders (materialized path indexes)
    await db.folders.create_index(
        [("user_id", ASCENDING), ("parent_id", ASCENDING), ("name", ASCENDING)],
        name="idx_folder_user_parent_name",
    )
    await db.folders.create_index(
        [("user_id", ASCENDING), ("ancestors", ASCENDING)],
        name="idx_folder_user_ancestors",
    )

    # Questions
    await db.questions.create_index(
        [("user_id", ASCENDING), ("folder_id", ASCENDING), ("srs.next_due_at", ASCENDING)],
        name="idx_q_user_folder_due",
    )
    await db.questions.create_index(
        [("user_id", ASCENDING), ("srs.next_due_at", ASCENDING)],
        name="idx_q_user_due",
    )
    await db.questions.create_index(
        [("user_id", ASCENDING), ("srs.is_practiced", ASCENDING), ("srs.last_practiced_at", DESCENDING)],
        name="idx_q_user_practiced",
    )
    await db.questions.create_index(
        [("user_id", ASCENDING), ("folder_id", ASCENDING), ("stem_normalized", ASCENDING)],
        name="idx_q_user_folder_stem",
    )

    # Revision sessions
    await db.revision_sessions.create_index(
        [("user_id", ASCENDING), ("status", ASCENDING), ("updated_at", DESCENDING)],
        name="idx_session_user_status",
    )

    # Review events (idempotency per user + client_event_id)
    await db.review_events.create_index(
        [("user_id", ASCENDING), ("client_event_id", ASCENDING)],
        unique=True,
        name="uniq_review_client_event",
    )
    await db.review_events.create_index(
        [("session_id", ASCENDING), ("created_at", DESCENDING)],
        name="idx_review_session_created",
    )
    await db.review_events.create_index(
        [("user_id", ASCENDING), ("created_at", DESCENDING)],
        name="idx_review_user_created",
    )

    # Cached & pinned per-question AI responses (TTL skips null expires_at when pinned)
    await db.question_ai_responses.create_index(
        [
            ("user_id", ASCENDING),
            ("question_id", ASCENDING),
            ("mode", ASCENDING),
            ("selected_option_id", ASCENDING),
            ("prompt_hash", ASCENDING),
        ],
        unique=True,
        name="uniq_ai_response_key",
    )
    await db.question_ai_responses.create_index(
        [("expires_at", ASCENDING)],
        expireAfterSeconds=0,
        name="ttl_ai_response_expiry",
    )
    await db.question_ai_responses.create_index(
        [("user_id", ASCENDING), ("question_id", ASCENDING), ("updated_at", DESCENDING)],
        name="idx_ai_notes_lookup",
    )


async def down(db: AsyncDatabase[dict[str, Any]]) -> None:
    await _safe_drop_index(db.users, "uniq_user_email")
    await _safe_drop_index(db.refresh_tokens, "uniq_refresh_token_hash")
    await _safe_drop_index(db.refresh_tokens, "ttl_refresh_tokens")
    await _safe_drop_index(db.refresh_tokens, "idx_refresh_user")
    await _safe_drop_index(db.password_reset_tokens, "uniq_reset_token_hash")
    await _safe_drop_index(db.password_reset_tokens, "ttl_reset_tokens")
    await _safe_drop_index(db.folders, "idx_folder_user_parent_name")
    await _safe_drop_index(db.folders, "idx_folder_user_ancestors")
    await _safe_drop_index(db.questions, "idx_q_user_folder_due")
    await _safe_drop_index(db.questions, "idx_q_user_due")
    await _safe_drop_index(db.questions, "idx_q_user_practiced")
    await _safe_drop_index(db.questions, "idx_q_user_folder_stem")
    await _safe_drop_index(db.revision_sessions, "idx_session_user_status")
    await _safe_drop_index(db.review_events, "uniq_review_client_event")
    await _safe_drop_index(db.review_events, "idx_review_session_created")
    await _safe_drop_index(db.review_events, "idx_review_user_created")
    await _safe_drop_index(db.question_ai_responses, "uniq_ai_response_key")
    await _safe_drop_index(db.question_ai_responses, "ttl_ai_response_expiry")
    await _safe_drop_index(db.question_ai_responses, "idx_ai_notes_lookup")
