from __future__ import annotations

import hashlib
from datetime import timedelta
from typing import Any

from bson import ObjectId
from langchain_core.tools import BaseTool, tool
from pydantic import BaseModel, Field
from pymongo.asynchronous.database import AsyncDatabase

from app.core.deps import parse_object_id
from app.core.security import ensure_utc, utc_now


def compute_prompt_hash(user_prompt: str | None) -> str:
    normalized = (user_prompt or "").strip().lower()
    if not normalized:
        return "none"
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()[:24]


class LookupCacheArgs(BaseModel):
    question_id: str
    mode: str
    selected_option_id: str | None = None
    prompt_hash: str = "none"


class SaveCacheArgs(BaseModel):
    question_id: str
    mode: str
    selected_option_id: str | None = None
    prompt_hash: str = "none"
    user_prompt: str | None = None
    content: str = Field(min_length=1)
    model_used: str
    ttl_days: int = Field(default=30, ge=1, le=365)


def serialize_ai_note(doc: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": str(doc["_id"]),
        "question_id": str(doc["question_id"]),
        "mode": doc["mode"],
        "selected_option_id": doc.get("selected_option_id"),
        "user_prompt": doc.get("user_prompt"),
        "content": doc["content"],
        "model_used": doc.get("model_used", "unknown"),
        "is_pinned": bool(doc.get("is_pinned", False)),
        "expires_at": ensure_utc(doc.get("expires_at")),
        "created_at": ensure_utc(doc["created_at"]) or utc_now(),
        "updated_at": ensure_utc(doc["updated_at"]) or utc_now(),
    }


def build_cache_tools(
    db: AsyncDatabase[dict[str, Any]],
    user_id: ObjectId,
) -> dict[str, BaseTool]:
    """Create MongoDB cache lookup/save LangChain tools for per-question AI notes."""

    @tool("lookup_cached_ai_response", args_schema=LookupCacheArgs)
    async def lookup_cached_ai_response(
        question_id: str,
        mode: str,
        selected_option_id: str | None = None,
        prompt_hash: str = "none",
    ) -> dict[str, Any]:
        """Look up a previously cached or pinned AI response for the exact question/mode key."""
        qid = parse_object_id(question_id, "question_id")
        doc = await db.question_ai_responses.find_one(
            {
                "user_id": user_id,
                "question_id": qid,
                "mode": mode,
                "selected_option_id": selected_option_id,
                "prompt_hash": prompt_hash,
            }
        )
        if doc is None:
            return {"hit": False, "note": None}
        return {"hit": True, "note": serialize_ai_note(doc)}

    @tool("save_ai_response", args_schema=SaveCacheArgs)
    async def save_ai_response(
        question_id: str,
        mode: str,
        selected_option_id: str | None,
        prompt_hash: str,
        user_prompt: str | None,
        content: str,
        model_used: str,
        ttl_days: int = 30,
    ) -> dict[str, Any]:
        """Upsert an AI companion response into MongoDB while preserving pinned retention."""
        qid = parse_object_id(question_id, "question_id")
        now = utc_now()
        key = {
            "user_id": user_id,
            "question_id": qid,
            "mode": mode,
            "selected_option_id": selected_option_id,
            "prompt_hash": prompt_hash,
        }
        existing = await db.question_ai_responses.find_one(key, {"is_pinned": 1})
        keep_pinned = bool(existing and existing.get("is_pinned", False))
        expires_at = None if keep_pinned else now + timedelta(days=ttl_days)

        await db.question_ai_responses.update_one(
            key,
            {
                "$set": {
                    "user_prompt": user_prompt,
                    "content": content,
                    "model_used": model_used,
                    "is_pinned": keep_pinned,
                    "expires_at": expires_at,
                    "updated_at": now,
                },
                "$setOnInsert": {"created_at": now},
            },
            upsert=True,
        )
        saved = await db.question_ai_responses.find_one(key)
        assert saved is not None
        return {"saved": True, "note": serialize_ai_note(saved)}

    return {
        "lookup_cached_ai_response": lookup_cached_ai_response,
        "save_ai_response": save_ai_response,
    }
