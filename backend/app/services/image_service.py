"""High-level image metadata, inline reference tracking, deduplication, and orphan cleanup."""

from __future__ import annotations

import hashlib
import logging
import re
from collections.abc import Iterable
from typing import Any
from uuid import uuid4

from bson import ObjectId
from pymongo.asynchronous.database import AsyncDatabase
from pymongo.errors import DuplicateKeyError

from app.core.config import Settings
from app.core.deps import parse_object_id
from app.core.errors import AppError, ConflictError, NotFoundError
from app.core.security import ensure_utc, utc_now
from app.schemas.image import ImageOut, ImageSource
from app.services.image_storage import (
    ImageStorageBackend,
    LocalImageStorageBackend,
    S3ImageStorageBackend,
    detect_image_type,
    sanitize_image_filename,
)

logger = logging.getLogger(__name__)

IMAGE_API_PREFIX = "/api/v1/images/"
IMAGE_URL_ID_RE = re.compile(r"/api/v1/images/([0-9a-f]{24})")
MARKDOWN_IMAGE_RE = re.compile(r"!\[([^\]]*)\]\((/api/v1/images/([0-9a-f]{24}))\)")


def format_image_url(image_id: str) -> str:
    return f"{IMAGE_API_PREFIX}{image_id}"


def format_image_markdown(image_id: str, alt_text: str | None = None) -> str:
    clean_alt = (alt_text or "image").replace("[", "(").replace("]", ")").replace("\n", " ").strip()
    clean_alt = clean_alt[:120] or "image"
    return f"![{clean_alt}]({format_image_url(image_id)})"


def extract_image_ids_from_texts(texts: Iterable[str | None]) -> list[str]:
    seen: set[str] = set()
    ordered: list[str] = []
    for text in texts:
        if not text:
            continue
        for match in IMAGE_URL_ID_RE.finditer(text):
            iid = match.group(1)
            if iid not in seen:
                seen.add(iid)
                ordered.append(iid)
    return ordered


def extract_question_image_ids(doc_or_fields: dict[str, Any]) -> list[str]:
    texts: list[str | None] = [
        doc_or_fields.get("question_text"),
        doc_or_fields.get("front"),
        doc_or_fields.get("back"),
    ]
    for opt in doc_or_fields.get("options") or []:
        if isinstance(opt, dict):
            texts.append(opt.get("text"))
            texts.append(opt.get("explanation"))
    return extract_image_ids_from_texts(texts)


def strip_image_markdown(text: str) -> str:
    return MARKDOWN_IMAGE_RE.sub("", text)


def format_image_out(doc: dict[str, Any]) -> ImageOut:
    image_id = str(doc["_id"])
    alt_text = doc.get("alt_text")
    return ImageOut(
        id=image_id,
        url=format_image_url(image_id),
        markdown=format_image_markdown(image_id, alt_text or doc.get("original_filename")),
        content_type=str(doc["content_type"]),
        ext=str(doc["ext"]),
        size_bytes=int(doc["size_bytes"]),
        original_filename=str(doc.get("original_filename") or f"image.{doc['ext']}"),
        alt_text=alt_text,
        source=doc.get("source", "upload"),
        source_url=doc.get("source_url"),
        attribution=doc.get("attribution"),
        created_at=ensure_utc(doc.get("created_at")) or utc_now(),
    )


def resolve_storage_for_doc(
    primary_storage: ImageStorageBackend,
    settings: Settings,
    doc: dict[str, Any],
) -> ImageStorageBackend:
    """Resolve the right storage backend for an existing image record."""
    recorded = str(doc.get("storage_backend") or primary_storage.backend_name)
    if recorded == primary_storage.backend_name:
        return primary_storage
    if recorded == "local":
        return LocalImageStorageBackend(settings.resolved_local_image_dir)
    if recorded == "s3" and settings.s3_configured:
        return S3ImageStorageBackend(
            bucket_name=settings.s3_bucket_name,
            region=settings.s3_region,
            prefix=settings.s3_prefix,
            endpoint_url=settings.s3_endpoint_url or None,
            access_key_id=settings.s3_access_key_id or None,
            secret_access_key=settings.s3_secret_access_key or None,
        )
    return primary_storage


async def save_image_bytes(
    db: AsyncDatabase[dict[str, Any]],
    storage: ImageStorageBackend,
    user_id: ObjectId,
    data: bytes,
    *,
    original_filename: str | None = None,
    source: ImageSource = "upload",
    max_bytes: int = 10 * 1024 * 1024,
    source_url: str | None = None,
    attribution: str | None = None,
    alt_text: str | None = None,
) -> dict[str, Any]:
    """Validate, deduplicate per user via SHA-256, store bytes, and persist metadata."""
    if not data:
        raise AppError("The uploaded image is empty.", status_code=400, code="INVALID_IMAGE")
    if len(data) > max_bytes:
        raise AppError(
            f"This image exceeds the {max_bytes // (1024 * 1024)} MB upload limit.",
            status_code=413,
            code="IMAGE_TOO_LARGE",
        )

    detected = detect_image_type(data)
    if detected is None:
        raise AppError(
            "Unsupported image format. Please use PNG, JPG, WebP, or GIF.",
            status_code=400,
            code="UNSUPPORTED_IMAGE_TYPE",
        )
    content_type, ext = detected
    digest = hashlib.sha256(data).hexdigest()

    existing = await db.images.find_one({"user_id": user_id, "sha256": digest})
    if existing is not None:
        return existing

    clean_filename = sanitize_image_filename(original_filename, ext)
    storage_key = f"{user_id}/{uuid4().hex}.{ext}"
    await storage.put_bytes(storage_key, data, content_type)

    now = utc_now()
    doc: dict[str, Any] = {
        "user_id": user_id,
        "storage_backend": storage.backend_name,
        "storage_key": storage_key,
        "content_type": content_type,
        "ext": ext,
        "size_bytes": len(data),
        "sha256": digest,
        "original_filename": clean_filename,
        "alt_text": (alt_text.strip()[:200] if alt_text and alt_text.strip() else None),
        "source": source,
        "source_url": source_url,
        "attribution": (attribution.strip()[:300] if attribution and attribution.strip() else None),
        "created_at": now,
    }
    try:
        res = await db.images.insert_one(doc)
        doc["_id"] = res.inserted_id
        return doc
    except DuplicateKeyError:
        # Another concurrent upload of the same image won the insert
        await storage.delete_object(storage_key)
        winner = await db.images.find_one({"user_id": user_id, "sha256": digest})
        assert winner is not None
        return winner


async def get_image_doc_for_viewer(
    db: AsyncDatabase[dict[str, Any]],
    viewer_user: dict[str, Any],
    image_id_str: str,
) -> dict[str, Any]:
    """Return image doc if viewer is the owner or a live-verified active admin; else 404."""
    iid = parse_object_id(image_id_str, "image_id")
    doc = await db.images.find_one({"_id": iid})
    if doc is None:
        raise NotFoundError("Image not found.")

    if doc["user_id"] == viewer_user["_id"]:
        return doc

    if viewer_user.get("role") == "admin":
        live_admin = await db.users.find_one(
            {"_id": viewer_user["_id"]},
            {"role": 1, "is_active": 1},
        )
        if (
            live_admin is not None
            and live_admin.get("is_active", True)
            and live_admin.get("role") == "admin"
        ):
            return doc

    raise NotFoundError("Image not found.")


async def cleanup_unreferenced_images(
    db: AsyncDatabase[dict[str, Any]],
    primary_storage: ImageStorageBackend,
    settings: Settings,
    user_id: ObjectId,
    candidate_image_ids: Iterable[str],
) -> int:
    """Delete images owned by user_id that are no longer referenced by any question or AI job."""
    oids: list[ObjectId] = []
    id_strs: list[str] = []
    seen: set[str] = set()
    for raw_id in candidate_image_ids:
        if raw_id in seen:
            continue
        seen.add(raw_id)
        if ObjectId.is_valid(raw_id):
            oids.append(ObjectId(raw_id))
            id_strs.append(raw_id)
    if not oids:
        return 0

    docs = await db.images.find(
        {"_id": {"$in": oids}, "user_id": user_id}
    ).to_list(length=len(oids))
    if not docs:
        return 0

    deleted = 0
    for doc in docs:
        iid_str = str(doc["_id"])
        ref_count = await db.questions.count_documents(
            {"user_id": user_id, "image_ids": iid_str},
            limit=1,
        )
        if ref_count > 0:
            continue
        preview_ref = await db.anki_import_previews.count_documents(
            {"user_id": user_id, "staged_image_ids": iid_str},
            limit=1,
        )
        if preview_ref > 0:
            continue
        job_ref = await db.ai_jobs.count_documents(
            {"user_id": user_id, "image_ids": iid_str},
            limit=1,
        )
        if job_ref > 0:
            continue

        storage = resolve_storage_for_doc(primary_storage, settings, doc)
        try:
            await storage.delete_object(doc["storage_key"])
        except Exception:
            logger.warning(
                "Failed to delete image object from storage",
                extra={"image_id": iid_str, "storage_backend": doc.get("storage_backend")},
            )
        await db.images.delete_one({"_id": doc["_id"], "user_id": user_id})
        deleted += 1

    return deleted


async def delete_image_owned(
    db: AsyncDatabase[dict[str, Any]],
    primary_storage: ImageStorageBackend,
    settings: Settings,
    user_id: ObjectId,
    image_id_str: str,
) -> None:
    iid = parse_object_id(image_id_str, "image_id")
    doc = await db.images.find_one({"_id": iid, "user_id": user_id})
    if doc is None:
        raise NotFoundError("Image not found.")

    ref_count = await db.questions.count_documents(
        {"user_id": user_id, "image_ids": image_id_str},
        limit=1,
    )
    if ref_count > 0:
        raise ConflictError("This image is still used by one or more cards.")

    storage = resolve_storage_for_doc(primary_storage, settings, doc)
    await storage.delete_object(doc["storage_key"])
    await db.images.delete_one({"_id": iid, "user_id": user_id})
