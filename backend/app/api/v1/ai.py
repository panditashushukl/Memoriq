from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query, Request, status
from fastapi.responses import StreamingResponse
from pymongo.asynchronous.database import AsyncDatabase

from app.ai import job_manager
from app.ai.schemas import (
    AiJobOut,
    AiNoteListResponse,
    AssistRequest,
    BatchGenerateRequest,
    PinToggleRequest,
    PinToggleResponse,
    PublicBatchGenerateResponse,
)
from app.ai.service import AiService
from app.api.v1.images import get_image_storage
from app.core.config import Settings, get_settings
from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.errors import AppError
from app.services.image_storage import ImageStorageBackend


def require_ai_enabled(settings: Settings = Depends(get_settings)) -> None:
    if not settings.ai_enabled:
        raise AppError(
            message="This feature is currently unavailable.",
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            code="AI_DISABLED",
        )


router = APIRouter(
    prefix="/ai",
    tags=["ai"],
    dependencies=[Depends(require_ai_enabled)],
)


def get_ai_service(request: Request) -> AiService:
    return request.app.state.ai_service


@router.post("/questions/generate", response_model=PublicBatchGenerateResponse)
async def generate_question_batch(
    payload: BatchGenerateRequest,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncDatabase[dict[str, Any]] = Depends(get_db),
    ai_service: AiService = Depends(get_ai_service),
) -> PublicBatchGenerateResponse:
    res = await ai_service.generate_batch(db, current_user["_id"], payload)
    return PublicBatchGenerateResponse(
        questions=res.questions,
        requested_count=res.requested_count,
        valid_count=res.valid_count,
        dropped_count=res.dropped_count,
        warnings=res.warnings,
        folder_breadcrumb=res.folder_breadcrumb,
    )


@router.post(
    "/questions/generate-async",
    response_model=AiJobOut,
    status_code=status.HTTP_202_ACCEPTED,
)
async def generate_question_batch_async(
    payload: BatchGenerateRequest,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncDatabase[dict[str, Any]] = Depends(get_db),
    ai_service: AiService = Depends(get_ai_service),
) -> AiJobOut:
    return await job_manager.enqueue_batch_generation_job(
        db, ai_service, current_user["_id"], payload
    )


@router.get("/jobs/latest", response_model=AiJobOut | None)
async def get_latest_job(
    folder_id: str | None = Query(default=None),
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncDatabase[dict[str, Any]] = Depends(get_db),
) -> AiJobOut | None:
    return await job_manager.get_latest_ai_job(db, current_user["_id"], folder_id)


@router.get("/jobs/{job_id}", response_model=AiJobOut)
async def get_job_status(
    job_id: str,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncDatabase[dict[str, Any]] = Depends(get_db),
) -> AiJobOut:
    return await job_manager.get_ai_job(db, current_user["_id"], job_id)


@router.delete("/jobs/{job_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_job(
    job_id: str,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncDatabase[dict[str, Any]] = Depends(get_db),
    settings: Settings = Depends(get_settings),
    storage: ImageStorageBackend = Depends(get_image_storage),
) -> None:
    await job_manager.clear_ai_job_drafts(
        db,
        current_user["_id"],
        job_id,
        storage=storage,
        settings=settings,
    )


@router.post("/questions/{question_id}/assist")
async def assist_question_stream(
    question_id: str,
    payload: AssistRequest,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncDatabase[dict[str, Any]] = Depends(get_db),
    ai_service: AiService = Depends(get_ai_service),
) -> StreamingResponse:
    generator = ai_service.stream_companion_assist(
        db, current_user["_id"], question_id, payload
    )
    return StreamingResponse(
        generator,
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.get("/questions/{question_id}/notes", response_model=AiNoteListResponse)
async def list_question_ai_notes(
    question_id: str,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncDatabase[dict[str, Any]] = Depends(get_db),
    ai_service: AiService = Depends(get_ai_service),
) -> AiNoteListResponse:
    return await ai_service.list_notes(db, current_user["_id"], question_id)


@router.post(
    "/questions/{question_id}/notes/{note_id}/pin",
    response_model=PinToggleResponse,
)
async def toggle_note_pin(
    question_id: str,
    note_id: str,
    payload: PinToggleRequest,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncDatabase[dict[str, Any]] = Depends(get_db),
    ai_service: AiService = Depends(get_ai_service),
) -> PinToggleResponse:
    return await ai_service.toggle_pin(
        db, current_user["_id"], question_id, note_id, payload.is_pinned
    )


@router.delete(
    "/questions/{question_id}/notes/{note_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def delete_question_ai_note(
    question_id: str,
    note_id: str,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncDatabase[dict[str, Any]] = Depends(get_db),
    ai_service: AiService = Depends(get_ai_service),
) -> None:
    await ai_service.delete_note(db, current_user["_id"], question_id, note_id)
