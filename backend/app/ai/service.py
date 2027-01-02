from __future__ import annotations

import json
import logging
from collections.abc import AsyncIterator
from datetime import timedelta
from typing import Any

from bson import ObjectId
from pymongo.asynchronous.database import AsyncDatabase

from app.ai.config import AiConfig
from app.ai.graphs.batch_generator import StageCallback, build_batch_generator_graph
from app.ai.graphs.companion_graph import build_companion_prepare_graph
from app.ai.rate_limiter import AsyncTokenBucketLimiter
from app.ai.router import FreeTierModelRouter, ModelRouterProtocol
from app.ai.schemas import (
    AiNoteListResponse,
    AssistRequest,
    BatchGenerateRequest,
    BatchGenerateResponse,
    PinToggleResponse,
    PublicAiNoteOut,
)
from app.ai.tools.cache_tools import serialize_ai_note
from app.ai.tools.registry import ToolRegistry
from app.core.config import Settings
from app.core.deps import parse_object_id
from app.core.errors import AppError, NotFoundError
from app.core.security import utc_now
from app.services.image_search_service import ImageSearchProvider
from app.services.image_storage import ImageStorageBackend

logger = logging.getLogger(__name__)


def _format_sse(event: str, data: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(data, default=str)}\n\n"


def to_public_note(raw: dict[str, Any]) -> PublicAiNoteOut:
    """Strip internal model metadata before returning AI notes to learners."""
    return PublicAiNoteOut(
        id=raw["id"],
        question_id=raw["question_id"],
        mode=raw["mode"],
        selected_option_id=raw.get("selected_option_id"),
        user_prompt=raw.get("user_prompt"),
        content=raw["content"],
        is_pinned=bool(raw.get("is_pinned", False)),
        expires_at=raw.get("expires_at"),
        created_at=raw["created_at"],
        updated_at=raw["updated_at"],
    )


class AiService:
    """High-level facade wiring rate limiting, ToolRegistry, FreeTierModelRouter, and LangGraph pipelines."""

    def __init__(
        self,
        config: AiConfig,
        router: ModelRouterProtocol | None = None,
        rate_limiter: AsyncTokenBucketLimiter | None = None,
        image_storage: ImageStorageBackend | None = None,
        image_search_provider: ImageSearchProvider | None = None,
    ) -> None:
        self.config = config
        self.router: ModelRouterProtocol = router or FreeTierModelRouter(config)
        self.rate_limiter = rate_limiter or AsyncTokenBucketLimiter(config.rate_limit_rpm)
        self.image_storage = image_storage
        self.image_search_provider = image_search_provider

    @classmethod
    def from_settings(
        cls,
        settings: Settings,
        *,
        image_storage: ImageStorageBackend | None = None,
        image_search_provider: ImageSearchProvider | None = None,
    ) -> AiService:
        return cls(
            AiConfig.from_settings(settings),
            image_storage=image_storage,
            image_search_provider=image_search_provider,
        )

    def _build_tools(self, db: AsyncDatabase[dict[str, Any]], user_id: ObjectId) -> ToolRegistry:
        return ToolRegistry(
            db,
            user_id,
            image_storage=self.image_storage,
            image_search_provider=self.image_search_provider,
            image_max_bytes=self.config.image_max_upload_bytes,
            image_search_enabled=self.config.image_search_enabled,
        )

    async def generate_batch(
        self,
        db: AsyncDatabase[dict[str, Any]],
        user_id: ObjectId,
        request: BatchGenerateRequest,
        *,
        on_stage: StageCallback | None = None,
    ) -> BatchGenerateResponse:
        await self.rate_limiter.acquire(str(user_id))
        tools = self._build_tools(db, user_id)
        graph = build_batch_generator_graph(
            router=self.router,
            tools=tools,
            thinking_level=self.config.batch_thinking_level,
            on_stage=on_stage,
            max_searched_images=self.config.max_searched_images_per_batch,
        )
        final_state = await graph.ainvoke({"request": request})
        resp: BatchGenerateResponse = final_state["response"]
        logger.info(
            "AI batch generated",
            extra={
                "user_id": str(user_id),
                "model_used": resp.model_used,
                "generation_ms": resp.generation_ms,
                "valid_count": resp.valid_count,
                "dropped_count": resp.dropped_count,
                "repair_used": resp.repair_used,
            },
        )
        return resp

    async def stream_companion_assist(
        self,
        db: AsyncDatabase[dict[str, Any]],
        user_id: ObjectId,
        question_id: str,
        request: AssistRequest,
    ) -> AsyncIterator[str]:
        """Yield sanitized Server-Sent Events: event: status | meta | chunk | done | error."""
        parse_object_id(question_id, "question_id")
        if request.mode == "custom" and not request.user_prompt:
            yield _format_sse(
                "error",
                {"code": "VALIDATION_ERROR", "message": "Please type a question to ask."},
            )
            return

        yield _format_sse("status", {"message": "Reading this card and preparing an explanation…"})

        tools = self._build_tools(db, user_id)
        prepare_graph = build_companion_prepare_graph(
            tools=tools,
            router=self.router,
            assist_thinking_level=self.config.assist_thinking_level,
        )

        try:
            state = await prepare_graph.ainvoke(
                {
                    "question_id": question_id,
                    "request": request,
                    "ttl_days": self.config.cache_ttl_days,
                }
            )
        except AppError as exc:
            logger.warning(
                "AI companion prepare failed",
                extra={"user_id": str(user_id), "code": exc.code, "details": exc.details},
            )
            safe_msg = (
                exc.message
                if exc.status_code < 500
                else "Couldn't prepare an explanation right now. Please try again."
            )
            yield _format_sse("error", {"code": exc.code, "message": safe_msg})
            return
        except Exception:
            logger.exception("Unexpected AI companion prepare error", extra={"user_id": str(user_id)})
            yield _format_sse(
                "error",
                {"code": "AI_ERROR", "message": "Couldn't prepare an explanation right now. Please try again."},
            )
            return

        # Cache hit: stream instantly with zero developer/cache metadata exposed
        if state.get("cache_hit") and state.get("cached_note"):
            raw_note = state["cached_note"]
            public_note = to_public_note(raw_note).model_dump(mode="json")
            logger.info(
                "AI companion cache hit",
                extra={"user_id": str(user_id), "question_id": question_id, "mode": request.mode},
            )
            yield _format_sse("meta", {"mode": request.mode, "note_id": raw_note["id"]})
            yield _format_sse("chunk", {"text": raw_note["content"]})
            yield _format_sse("done", {"note": public_note})
            return

        try:
            await self.rate_limiter.acquire(str(user_id))
        except AppError as exc:
            yield _format_sse("error", {"code": exc.code, "message": exc.message})
            return

        yield _format_sse("status", {"message": "Writing a clear explanation…"})

        save_tool = tools.get("save_ai_response")
        full_chunks: list[str] = []
        model_used = state.get("model_used") or ""
        meta_sent = False

        try:
            pre_generated = state.get("generated_content")
            if pre_generated:
                meta_sent = True
                yield _format_sse("meta", {"mode": request.mode})
                full_chunks.append(pre_generated)
                yield _format_sse("chunk", {"text": pre_generated})
            else:
                async for text_chunk, used_model in self.router.stream_text(
                    system_instruction=state["system_instruction"],
                    prompt=state["prompt"],
                    thinking_level=self.config.assist_thinking_level,
                    max_output_tokens=self.config.max_output_tokens_assist,
                ):
                    if not meta_sent:
                        model_used = used_model
                        meta_sent = True
                        yield _format_sse("meta", {"mode": request.mode})
                    full_chunks.append(text_chunk)
                    yield _format_sse("chunk", {"text": text_chunk})
        except AppError as exc:
            logger.warning(
                "AI companion stream error",
                extra={"user_id": str(user_id), "code": exc.code, "details": exc.details},
            )
            safe_msg = (
                exc.message
                if exc.status_code < 500
                else "Our study assistant couldn't finish right now. Please try again."
            )
            yield _format_sse("error", {"code": exc.code, "message": safe_msg})
            return
        except Exception:
            logger.exception("Unexpected AI companion stream error", extra={"user_id": str(user_id)})
            yield _format_sse(
                "error",
                {"code": "AI_ERROR", "message": "Our study assistant couldn't finish right now. Please try again."},
            )
            return

        complete_text = "".join(full_chunks).strip()
        if not complete_text:
            yield _format_sse(
                "error",
                {"code": "AI_EMPTY_RESPONSE", "message": "No explanation was generated. Please try again."},
            )
            return

        saved_res = await save_tool.ainvoke(
            {
                "question_id": question_id,
                "mode": request.mode,
                "selected_option_id": request.selected_option_id,
                "prompt_hash": state["prompt_hash"],
                "user_prompt": request.user_prompt,
                "content": complete_text,
                "model_used": model_used or self.config.model_chain[0],
                "ttl_days": self.config.cache_ttl_days,
            }
        )
        logger.info(
            "AI companion response saved",
            extra={
                "user_id": str(user_id),
                "question_id": question_id,
                "mode": request.mode,
                "model_used": model_used,
            },
        )
        public_note = to_public_note(saved_res["note"]).model_dump(mode="json")
        yield _format_sse("done", {"note": public_note})

    async def list_notes(
        self,
        db: AsyncDatabase[dict[str, Any]],
        user_id: ObjectId,
        question_id: str,
    ) -> AiNoteListResponse:
        qid = parse_object_id(question_id, "question_id")
        exists = await db.questions.find_one({"_id": qid, "user_id": user_id}, {"_id": 1})
        if exists is None:
            raise NotFoundError("Card not found.")
        docs = (
            await db.question_ai_responses.find({"user_id": user_id, "question_id": qid})
            .sort([("is_pinned", -1), ("updated_at", -1)])
            .to_list(length=50)
        )
        return AiNoteListResponse(
            notes=[to_public_note(serialize_ai_note(d)) for d in docs]
        )

    async def toggle_pin(
        self,
        db: AsyncDatabase[dict[str, Any]],
        user_id: ObjectId,
        question_id: str,
        note_id: str,
        is_pinned: bool,
    ) -> PinToggleResponse:
        qid = parse_object_id(question_id, "question_id")
        nid = parse_object_id(note_id, "note_id")
        now = utc_now()
        expires_at = None if is_pinned else now + timedelta(days=self.config.cache_ttl_days)
        res = await db.question_ai_responses.update_one(
            {"_id": nid, "question_id": qid, "user_id": user_id},
            {"$set": {"is_pinned": is_pinned, "expires_at": expires_at, "updated_at": now}},
        )
        if res.matched_count == 0:
            raise NotFoundError("Note not found.")
        doc = await db.question_ai_responses.find_one({"_id": nid, "user_id": user_id})
        assert doc is not None
        return PinToggleResponse(note=to_public_note(serialize_ai_note(doc)))

    async def delete_note(
        self,
        db: AsyncDatabase[dict[str, Any]],
        user_id: ObjectId,
        question_id: str,
        note_id: str,
    ) -> None:
        qid = parse_object_id(question_id, "question_id")
        nid = parse_object_id(note_id, "note_id")
        res = await db.question_ai_responses.delete_one(
            {"_id": nid, "question_id": qid, "user_id": user_id}
        )
        if res.deleted_count == 0:
            raise NotFoundError("Note not found.")
