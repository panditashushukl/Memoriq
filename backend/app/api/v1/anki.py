from __future__ import annotations

import asyncio
import logging
import time
from typing import Any

from fastapi import APIRouter, BackgroundTasks, Depends, File, Query, UploadFile
from fastapi.responses import FileResponse
from pymongo.asynchronous.database import AsyncDatabase

from app.api.v1.images import get_image_storage
from app.core.config import Settings, get_settings
from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.errors import AppError
from app.schemas.anki import (
    AnkiImportCommitRequest,
    AnkiImportCommitResponse,
    AnkiImportPreviewResponse,
)
from app.services import anki_service
from app.services.image_storage import ImageStorageBackend

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/anki", tags=["anki"])

_READ_CHUNK_BYTES = 256 * 1024


async def _read_upload_bounded(file: UploadFile, max_bytes: int) -> bytes:
    """Stream-read an UploadFile with a strict byte ceiling so oversized uploads cannot exhaust RAM."""
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = await file.read(_READ_CHUNK_BYTES)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise AppError(
                f"This file exceeds the {max_bytes // (1024 * 1024)} MB upload limit.",
                status_code=413,
                code="FILE_TOO_LARGE",
            )
        chunks.append(chunk)
    return b"".join(chunks)


@router.post("/import/preview", response_model=AnkiImportPreviewResponse)
async def preview_anki_import(
    file: UploadFile = File(...),
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncDatabase[dict[str, Any]] = Depends(get_db),
    settings: Settings = Depends(get_settings),
    storage: ImageStorageBackend = Depends(get_image_storage),
) -> AnkiImportPreviewResponse:
    """Parse an uploaded `.apkg` safely and return a preview payload without modifying folders/cards."""
    start = time.perf_counter()
    uid_str = str(current_user["_id"])
    filename = (file.filename or "deck.apkg").strip() or "deck.apkg"

    logger.info(
        "anki_import_preview_started",
        extra={
            "user_id": uid_str,
            "file_ext": filename.rsplit(".", 1)[-1].lower() if "." in filename else "",
        },
    )

    try:
        file_bytes = await _read_upload_bounded(file, settings.anki_max_upload_bytes)
        parsed = await asyncio.to_thread(
            anki_service.parse_apkg,
            file_bytes,
            max_upload_bytes=settings.anki_max_upload_bytes,
            max_uncompressed_bytes=settings.anki_max_uncompressed_bytes,
            max_cards=settings.anki_max_cards_per_import,
            max_image_bytes=settings.image_max_upload_bytes,
        )
        preview = await anki_service.stage_import_preview(
            db,
            current_user["_id"],
            source_filename=filename,
            parsed=parsed,
            settings=settings,
            storage=storage,
        )
        logger.info(
            "anki_import_preview_completed",
            extra={
                "user_id": uid_str,
                "folder_count": preview.total_folders,
                "card_count": preview.total_cards,
                "qa_count": preview.qa_count,
                "mcq_count": preview.mcq_count,
                "skipped_cards_count": preview.skipped_cards_count,
                "skipped_media_count": preview.skipped_media_count,
                "duration_ms": round((time.perf_counter() - start) * 1000, 2),
            },
        )
        return preview
    except AppError as exc:
        logger.warning(
            "anki_import_preview_failed",
            extra={
                "user_id": uid_str,
                "error_code": exc.code,
                "status_code": exc.status_code,
                "duration_ms": round((time.perf_counter() - start) * 1000, 2),
            },
        )
        raise
    finally:
        await file.close()


@router.post("/import/commit", response_model=AnkiImportCommitResponse, status_code=201)
async def commit_anki_import(
    payload: AnkiImportCommitRequest,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncDatabase[dict[str, Any]] = Depends(get_db),
    settings: Settings = Depends(get_settings),
    storage: ImageStorageBackend = Depends(get_image_storage),
) -> AnkiImportCommitResponse:
    """Create confirmed nested folders and bulk-insert validated cards from an Anki preview."""
    start = time.perf_counter()
    uid_str = str(current_user["_id"])

    logger.info(
        "anki_import_commit_started",
        extra={
            "user_id": uid_str,
            "has_preview_token": bool(payload.preview_token),
            "merge_existing": payload.merge_existing,
            "excluded_folders_count": len(payload.excluded_folder_keys),
            "excluded_cards_count": len(payload.excluded_card_keys),
        },
    )

    try:
        result = await anki_service.commit_anki_import(
            db,
            current_user["_id"],
            payload,
            storage=storage,
            settings=settings,
        )
        logger.info(
            "anki_import_commit_completed",
            extra={
                "user_id": uid_str,
                "created_folders_count": result.created_folders_count,
                "merged_folders_count": result.merged_folders_count,
                "imported_questions_count": result.imported_questions_count,
                "skipped_questions_count": result.skipped_questions_count,
                "notification_created": result.notification_created,
                "duration_ms": round((time.perf_counter() - start) * 1000, 2),
            },
        )
        return result
    except AppError as exc:
        logger.warning(
            "anki_import_commit_failed",
            extra={
                "user_id": uid_str,
                "error_code": exc.code,
                "status_code": exc.status_code,
                "duration_ms": round((time.perf_counter() - start) * 1000, 2),
            },
        )
        raise


@router.get("/export/folder/{folder_id}")
async def export_folder_as_apkg(
    folder_id: str,
    background_tasks: BackgroundTasks,
    include_subfolders: bool = Query(default=True),
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncDatabase[dict[str, Any]] = Depends(get_db),
    settings: Settings = Depends(get_settings),
    storage: ImageStorageBackend = Depends(get_image_storage),
) -> FileResponse:
    """Export a single folder (and optionally nested subfolders) as an Anki `.apkg` download."""
    start = time.perf_counter()
    uid_str = str(current_user["_id"])

    logger.info(
        "anki_export_folder_started",
        extra={
            "user_id": uid_str,
            "folder_id": folder_id,
            "include_subfolders": include_subfolders,
        },
    )

    try:
        tmp_path, download_name, folder_count, question_count = (
            await anki_service.export_to_apkg(
                db,
                current_user["_id"],
                folder_id_str=folder_id,
                include_subfolders=include_subfolders,
                storage=storage,
                settings=settings,
            )
        )
        background_tasks.add_task(anki_service.safe_unlink, tmp_path)
        logger.info(
            "anki_export_folder_completed",
            extra={
                "user_id": uid_str,
                "folder_id": folder_id,
                "folder_count": folder_count,
                "question_count": question_count,
                "duration_ms": round((time.perf_counter() - start) * 1000, 2),
            },
        )
        return FileResponse(
            path=tmp_path,
            media_type="application/octet-stream",
            filename=download_name,
            headers={
                "Content-Disposition": f'attachment; filename="{download_name}"',
            },
        )
    except AppError as exc:
        logger.warning(
            "anki_export_folder_failed",
            extra={
                "user_id": uid_str,
                "folder_id": folder_id,
                "error_code": exc.code,
                "status_code": exc.status_code,
                "duration_ms": round((time.perf_counter() - start) * 1000, 2),
            },
        )
        raise


@router.get("/export/all")
async def export_all_as_apkg(
    background_tasks: BackgroundTasks,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncDatabase[dict[str, Any]] = Depends(get_db),
    settings: Settings = Depends(get_settings),
    storage: ImageStorageBackend = Depends(get_image_storage),
) -> FileResponse:
    """Export the authenticated user's entire folder hierarchy and cards as one `.apkg` archive."""
    start = time.perf_counter()
    uid_str = str(current_user["_id"])

    logger.info("anki_export_all_started", extra={"user_id": uid_str})

    try:
        tmp_path, download_name, folder_count, question_count = (
            await anki_service.export_to_apkg(
                db,
                current_user["_id"],
                folder_id_str=None,
                include_subfolders=True,
                storage=storage,
                settings=settings,
            )
        )
        background_tasks.add_task(anki_service.safe_unlink, tmp_path)
        logger.info(
            "anki_export_all_completed",
            extra={
                "user_id": uid_str,
                "folder_count": folder_count,
                "question_count": question_count,
                "duration_ms": round((time.perf_counter() - start) * 1000, 2),
            },
        )
        return FileResponse(
            path=tmp_path,
            media_type="application/octet-stream",
            filename=download_name,
            headers={
                "Content-Disposition": f'attachment; filename="{download_name}"',
            },
        )
    except AppError as exc:
        logger.warning(
            "anki_export_all_failed",
            extra={
                "user_id": uid_str,
                "error_code": exc.code,
                "status_code": exc.status_code,
                "duration_ms": round((time.perf_counter() - start) * 1000, 2),
            },
        )
        raise
