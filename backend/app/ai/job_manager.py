"""Background AI batch generation job runner with MongoDB persistence and notification pushes."""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from bson import ObjectId
from pymongo.asynchronous.database import AsyncDatabase

from app.ai.schemas import AiJobOut, BatchGenerateRequest, DraftQuestionOut
from app.ai.service import AiService
from app.core.config import Settings
from app.core.deps import parse_object_id
from app.core.errors import AppError, NotFoundError
from app.core.security import ensure_utc, utc_now
from app.services.folder_service import get_folder_doc_or_404
from app.services.image_service import cleanup_unreferenced_images, extract_question_image_ids
from app.services.image_storage import ImageStorageBackend
from app.services.notification_service import create_notification, notification_broker

logger = logging.getLogger(__name__)

# Hold strong references to active background tasks so Python GC never cancels them mid-flight
_ACTIVE_TASKS: set[asyncio.Task[None]] = set()


def format_ai_job(doc: dict[str, Any]) -> AiJobOut:
    raw_drafts = doc.get("draft_questions") or []
    return AiJobOut(
        id=str(doc["_id"]),
        folder_id=str(doc["folder_id"]),
        folder_breadcrumb=doc.get("folder_breadcrumb", ""),
        status=doc.get("status", "queued"),
        stage_message=doc.get("stage_message", "Preparing your study set…"),
        progress_step=int(doc.get("progress_step", 0)),
        total_steps=int(doc.get("total_steps", 4)),
        requested_count=int(doc.get("requested_count", 0)),
        valid_count=int(doc.get("valid_count", 0)),
        questions=[DraftQuestionOut.model_validate(q) for q in raw_drafts],
        warnings=list(doc.get("warnings") or []),
        error_message=doc.get("error_message"),
        created_at=ensure_utc(doc.get("created_at")) or utc_now(),
        updated_at=ensure_utc(doc.get("updated_at")) or utc_now(),
        completed_at=ensure_utc(doc.get("completed_at")),
    )


async def _publish_job_update(
    user_id_str: str,
    job_doc: dict[str, Any],
) -> None:
    await notification_broker.publish(
        user_id_str,
        "ai_job",
        {
            "job_id": str(job_doc["_id"]),
            "folder_id": str(job_doc["folder_id"]),
            "status": job_doc["status"],
            "stage_message": job_doc["stage_message"],
            "progress_step": int(job_doc.get("progress_step", 0)),
            "total_steps": int(job_doc.get("total_steps", 4)),
            "valid_count": int(job_doc.get("valid_count", 0)),
        },
    )


async def _execute_job(
    db: AsyncDatabase[dict[str, Any]],
    ai_service: AiService,
    job_id: ObjectId,
    user_id: ObjectId,
    request: BatchGenerateRequest,
    folder_name: str,
    folder_breadcrumb: str,
) -> None:
    uid_str = str(user_id)

    async def on_stage(step: int, message: str) -> None:
        now = utc_now()
        await db.ai_jobs.update_one(
            {"_id": job_id, "user_id": user_id},
            {
                "$set": {
                    "status": "running",
                    "progress_step": step,
                    "stage_message": message,
                    "updated_at": now,
                }
            },
        )
        await notification_broker.publish(
            uid_str,
            "ai_job",
            {
                "job_id": str(job_id),
                "folder_id": request.folder_id,
                "status": "running",
                "stage_message": message,
                "progress_step": step,
                "total_steps": 4,
                "valid_count": 0,
            },
        )

    try:
        resp = await ai_service.generate_batch(
            db, user_id, request, on_stage=on_stage
        )
        now = utc_now()
        drafts = [q.model_dump() for q in resp.questions]
        job_image_ids: list[str] = []
        seen_iids: set[str] = set()
        for draft in drafts:
            for iid in extract_question_image_ids(draft):
                if iid not in seen_iids:
                    seen_iids.add(iid)
                    job_image_ids.append(iid)
        await db.ai_jobs.update_one(
            {"_id": job_id, "user_id": user_id},
            {
                "$set": {
                    "status": "completed",
                    "progress_step": 4,
                    "stage_message": f"{resp.valid_count} practice questions are ready to review!",
                    "valid_count": resp.valid_count,
                    "draft_questions": drafts,
                    "image_ids": job_image_ids,
                    "warnings": resp.warnings,
                    "folder_breadcrumb": resp.folder_breadcrumb or folder_breadcrumb,
                    "updated_at": now,
                    "completed_at": now,
                }
            },
        )
        logger.info(
            "Background AI batch job completed",
            extra={
                "user_id": uid_str,
                "job_id": str(job_id),
                "valid_count": resp.valid_count,
                "model_used": resp.model_used,
                "generation_ms": resp.generation_ms,
                "repair_used": resp.repair_used,
            },
        )
        await notification_broker.publish(
            uid_str,
            "ai_job",
            {
                "job_id": str(job_id),
                "folder_id": request.folder_id,
                "status": "completed",
                "stage_message": f"{resp.valid_count} practice questions are ready to review!",
                "progress_step": 4,
                "total_steps": 4,
                "valid_count": resp.valid_count,
            },
        )
        await create_notification(
            db,
            user_id=user_id,
            notif_type="ai_batch_ready",
            title="New questions ready",
            message=f"{resp.valid_count} new questions are ready in {folder_name}.",
            action_url=f"/create?tab=ai&jobId={job_id}",
        )
    except AppError as exc:
        now = utc_now()
        friendly_msg = exc.message
        if exc.status_code >= 500:
            friendly_msg = "We couldn't finish creating your study set right now. Please try again shortly."
        logger.warning(
            "Background AI batch job failed",
            extra={
                "user_id": uid_str,
                "job_id": str(job_id),
                "error_code": exc.code,
                "error_details": exc.details,
            },
        )
        await db.ai_jobs.update_one(
            {"_id": job_id, "user_id": user_id},
            {
                "$set": {
                    "status": "failed",
                    "stage_message": "Generation paused — please try again.",
                    "error_message": friendly_msg,
                    "updated_at": now,
                    "completed_at": now,
                }
            },
        )
        await notification_broker.publish(
            uid_str,
            "ai_job",
            {
                "job_id": str(job_id),
                "folder_id": request.folder_id,
                "status": "failed",
                "stage_message": friendly_msg,
                "progress_step": 0,
                "total_steps": 4,
                "valid_count": 0,
            },
        )
        await create_notification(
            db,
            user_id=user_id,
            notif_type="ai_batch_failed",
            title="Question generation couldn't finish",
            message=friendly_msg,
            action_url=f"/create?tab=ai&folderId={request.folder_id}",
        )
    except Exception:
        now = utc_now()
        friendly_msg = "We couldn't finish creating your study set right now. Please try again shortly."
        logger.exception(
            "Unexpected error in background AI batch job",
            extra={"user_id": uid_str, "job_id": str(job_id)},
        )
        await db.ai_jobs.update_one(
            {"_id": job_id, "user_id": user_id},
            {
                "$set": {
                    "status": "failed",
                    "stage_message": "Generation paused — please try again.",
                    "error_message": friendly_msg,
                    "updated_at": now,
                    "completed_at": now,
                }
            },
        )
        await notification_broker.publish(
            uid_str,
            "ai_job",
            {
                "job_id": str(job_id),
                "folder_id": request.folder_id,
                "status": "failed",
                "stage_message": friendly_msg,
                "progress_step": 0,
                "total_steps": 4,
                "valid_count": 0,
            },
        )
        await create_notification(
            db,
            user_id=user_id,
            notif_type="ai_batch_failed",
            title="Question generation couldn't finish",
            message=friendly_msg,
            action_url=f"/create?tab=ai&folderId={request.folder_id}",
        )


async def enqueue_batch_generation_job(
    db: AsyncDatabase[dict[str, Any]],
    ai_service: AiService,
    user_id: ObjectId,
    request: BatchGenerateRequest,
) -> AiJobOut:
    folder_oid = parse_object_id(request.folder_id, "folder_id")
    folder_doc = await get_folder_doc_or_404(db, user_id, folder_oid)
    folder_name = folder_doc["name"]
    folder_breadcrumb = " > ".join(folder_doc.get("path_names") or [folder_name])

    now = utc_now()
    job_doc: dict[str, Any] = {
        "user_id": user_id,
        "folder_id": folder_oid,
        "folder_breadcrumb": folder_breadcrumb,
        "status": "queued",
        "stage_message": "Reading your topic and existing folder cards…",
        "progress_step": 0,
        "total_steps": 4,
        "requested_count": request.count,
        "valid_count": 0,
        "draft_questions": [],
        "warnings": [],
        "error_message": None,
        "created_at": now,
        "updated_at": now,
        "completed_at": None,
    }
    res = await db.ai_jobs.insert_one(job_doc)
    job_doc["_id"] = res.inserted_id

    task = asyncio.create_task(
        _execute_job(
            db,
            ai_service,
            res.inserted_id,
            user_id,
            request,
            folder_name,
            folder_breadcrumb,
        )
    )
    _ACTIVE_TASKS.add(task)
    task.add_done_callback(_ACTIVE_TASKS.discard)

    await _publish_job_update(str(user_id), job_doc)
    return format_ai_job(job_doc)


async def get_ai_job(
    db: AsyncDatabase[dict[str, Any]],
    user_id: ObjectId,
    job_id_str: str,
) -> AiJobOut:
    jid = parse_object_id(job_id_str, "job_id")
    doc = await db.ai_jobs.find_one({"_id": jid, "user_id": user_id})
    if doc is None:
        raise NotFoundError("Generation request not found.")
    return format_ai_job(doc)


async def get_latest_ai_job(
    db: AsyncDatabase[dict[str, Any]],
    user_id: ObjectId,
    folder_id_str: str | None = None,
) -> AiJobOut | None:
    query: dict[str, Any] = {"user_id": user_id}
    if folder_id_str:
        query["folder_id"] = parse_object_id(folder_id_str, "folder_id")
    doc = await db.ai_jobs.find_one(query, sort=[("created_at", -1)])
    return format_ai_job(doc) if doc else None


async def clear_ai_job_drafts(
    db: AsyncDatabase[dict[str, Any]],
    user_id: ObjectId,
    job_id_str: str,
    *,
    storage: ImageStorageBackend | None = None,
    settings: Settings | None = None,
) -> None:
    jid = parse_object_id(job_id_str, "job_id")
    existing = await db.ai_jobs.find_one({"_id": jid, "user_id": user_id}, {"image_ids": 1})
    if existing is None:
        raise NotFoundError("Generation request not found.")
    old_image_ids = list(existing.get("image_ids") or [])
    await db.ai_jobs.delete_one({"_id": jid, "user_id": user_id})
    if old_image_ids and storage is not None and settings is not None:
        await cleanup_unreferenced_images(db, storage, settings, user_id, old_image_ids)
