from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, Depends, File, Form, Query, Request, Response, UploadFile, status
from fastapi.responses import RedirectResponse
from pymongo.asynchronous.database import AsyncDatabase

from app.core.config import Settings, get_settings
from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.errors import AppError
from app.schemas.image import (
    EmbedImageUrlRequest,
    ImageOut,
    ImageSearchResponse,
)
from app.services import image_service
from app.services.image_search_service import ImageSearchProvider
from app.services.image_storage import ImageStorageBackend

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/images", tags=["images"])

_READ_CHUNK_BYTES = 256 * 1024


def get_image_storage(request: Request) -> ImageStorageBackend:
    return request.app.state.image_storage


def get_image_search_provider(request: Request) -> ImageSearchProvider:
    return request.app.state.image_search_provider


async def _read_upload_bounded(file: UploadFile, max_bytes: int) -> bytes:
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = await file.read(_READ_CHUNK_BYTES)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise AppError(
                f"This image exceeds the {max_bytes // (1024 * 1024)} MB upload limit.",
                status_code=413,
                code="IMAGE_TOO_LARGE",
            )
        chunks.append(chunk)
    return b"".join(chunks)


@router.post("/upload", response_model=ImageOut, status_code=status.HTTP_201_CREATED)
async def upload_image(
    file: UploadFile = File(...),
    alt_text: str | None = Form(default=None),
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncDatabase[dict[str, Any]] = Depends(get_db),
    settings: Settings = Depends(get_settings),
    storage: ImageStorageBackend = Depends(get_image_storage),
) -> ImageOut:
    """Upload a PNG, JPG, WebP, or GIF image to the configured storage backend (local or S3)."""
    try:
        data = await _read_upload_bounded(file, settings.image_max_upload_bytes)
        doc = await image_service.save_image_bytes(
            db,
            storage,
            current_user["_id"],
            data,
            original_filename=file.filename or "image",
            source="upload",
            max_bytes=settings.image_max_upload_bytes,
            alt_text=alt_text,
        )
        return image_service.format_image_out(doc)
    finally:
        await file.close()


@router.get("/search", response_model=ImageSearchResponse)
async def search_images(
    q: str = Query(min_length=2, max_length=120),
    limit: int = Query(default=6, ge=1, le=12),
    _current_user: dict[str, Any] = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
    search_provider: ImageSearchProvider = Depends(get_image_search_provider),
) -> ImageSearchResponse:
    """Search existing public images (Wikimedia Commons). Does not generate images."""
    if not settings.image_search_enabled:
        raise AppError(
            "Image search is currently disabled.",
            status_code=503,
            code="IMAGE_SEARCH_DISABLED",
        )
    results = await search_provider.search_images(q, limit=limit)
    return ImageSearchResponse(query=q.strip(), results=results)


@router.post("/embed-url", response_model=ImageOut, status_code=status.HTTP_201_CREATED)
async def embed_image_from_url(
    payload: EmbedImageUrlRequest,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncDatabase[dict[str, Any]] = Depends(get_db),
    settings: Settings = Depends(get_settings),
    storage: ImageStorageBackend = Depends(get_image_storage),
    search_provider: ImageSearchProvider = Depends(get_image_search_provider),
) -> ImageOut:
    """Safely download a searched HTTPS image and store it in local or S3 storage."""
    if not settings.image_search_enabled:
        raise AppError(
            "Image search is currently disabled.",
            status_code=503,
            code="IMAGE_SEARCH_DISABLED",
        )
    raw, _content_type, ext = await search_provider.fetch_image_bytes(
        payload.image_url,
        max_bytes=settings.image_max_upload_bytes,
    )
    doc = await image_service.save_image_bytes(
        db,
        storage,
        current_user["_id"],
        raw,
        original_filename=f"{payload.alt_text or 'searched-image'}.{ext}",
        source="web_search",
        max_bytes=settings.image_max_upload_bytes,
        source_url=payload.source_page_url or payload.image_url,
        attribution=payload.attribution,
        alt_text=payload.alt_text,
    )
    return image_service.format_image_out(doc)


@router.get("/{image_id}")
async def serve_image(
    image_id: str,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncDatabase[dict[str, Any]] = Depends(get_db),
    settings: Settings = Depends(get_settings),
    storage: ImageStorageBackend = Depends(get_image_storage),
) -> Response:
    """Serve an image to its owner or an active admin (proxied or presigned S3 redirect)."""
    doc = await image_service.get_image_doc_for_viewer(db, current_user, image_id)
    target_storage = image_service.resolve_storage_for_doc(storage, settings, doc)

    if doc.get("storage_backend") == "s3" and settings.s3_serve_mode == "presigned":
        signed_url = target_storage.generate_presigned_url(
            doc["storage_key"],
            content_type=doc["content_type"],
            expires_in=settings.s3_presigned_url_ttl_seconds,
        )
        if signed_url:
            return RedirectResponse(
                url=signed_url,
                status_code=status.HTTP_307_TEMPORARY_REDIRECT,
                headers={"Cache-Control": "private, no-store"},
            )

    raw_bytes = await target_storage.get_bytes(doc["storage_key"])
    return Response(
        content=raw_bytes,
        media_type=doc["content_type"],
        headers={
            "Cache-Control": "private, max-age=86400",
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "default-src 'none'",
        },
    )


@router.delete("/{image_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_image(
    image_id: str,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncDatabase[dict[str, Any]] = Depends(get_db),
    settings: Settings = Depends(get_settings),
    storage: ImageStorageBackend = Depends(get_image_storage),
) -> None:
    """Delete an unreferenced image owned by the authenticated user."""
    await image_service.delete_image_owned(db, storage, settings, current_user["_id"], image_id)
