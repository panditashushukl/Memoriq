from __future__ import annotations

import math
import re
from collections import defaultdict
from typing import Any
from uuid import uuid4

from bson import ObjectId
from pymongo.asynchronous.database import AsyncDatabase

from app.core.config import Settings
from app.core.deps import parse_object_id
from app.core.errors import AppError, NotFoundError, ValidationAppError
from app.core.security import ensure_utc, utc_now
from app.schemas.common import FolderCountDelta
from app.schemas.question import (
    BulkCreateResponse,
    BulkMoveQuestionsResponse,
    McqOptionIn,
    McqOptionOut,
    McqQuestionCreateRequest,
    McqQuestionPayload,
    QaQuestionCreateRequest,
    QaQuestionPayload,
    QuestionDeleteResponse,
    QuestionListResponse,
    QuestionMutationResponse,
    QuestionOut,
    QuestionUpdateRequest,
    SrsStateOut,
    validate_question_items,
)
from app.services.folder_service import get_folder_doc_or_404, get_subtree_folder_ids
from app.services.image_service import (
    cleanup_unreferenced_images,
    extract_question_image_ids,
    strip_image_markdown,
)
from app.services.image_storage import ImageStorageBackend
from app.services.srs import initial_srs_state, is_due

_WHITESPACE_RE = re.compile(r"\s+")


def normalize_stem(text: str) -> str:
    return _WHITESPACE_RE.sub(" ", strip_image_markdown(text).strip().lower())


def _extract_stem(doc: dict[str, Any]) -> str:
    if doc["type"] == "mcq":
        return doc.get("question_text") or ""
    return doc.get("front") or ""


def format_question(
    doc: dict[str, Any],
    folder_lookup: dict[str, dict[str, Any]] | None = None,
) -> QuestionOut:
    srs = doc.get("srs") or {}
    fid = str(doc["folder_id"])
    f_info = folder_lookup.get(fid) if folder_lookup else None
    folder_name = f_info["name"] if f_info else None
    folder_breadcrumb = (
        " > ".join(f_info.get("path_names") or [f_info["name"]]) if f_info else None
    )

    options_out: list[McqOptionOut] | None = None
    if doc["type"] == "mcq":
        options_out = [
            McqOptionOut(
                id=opt["id"],
                text=opt["text"],
                is_correct=bool(opt["is_correct"]),
                explanation=opt.get("explanation"),
            )
            for opt in doc.get("options", [])
        ]

    return QuestionOut(
        id=str(doc["_id"]),
        folder_id=fid,
        folder_name=folder_name,
        folder_breadcrumb=folder_breadcrumb,
        type=doc["type"],
        question_text=doc.get("question_text"),
        options=options_out,
        front=doc.get("front"),
        back=doc.get("back"),
        image_ids=list(doc.get("image_ids") or extract_question_image_ids(doc)),
        srs=SrsStateOut(
            next_due_at=ensure_utc(srs.get("next_due_at")) or utc_now(),
            last_rating=srs.get("last_rating"),
            times_practiced=int(srs.get("times_practiced", 0)),
            last_practiced_at=ensure_utc(srs.get("last_practiced_at")),
            last_interval_seconds=(
                int(srs["last_interval_seconds"])
                if srs.get("last_interval_seconds") is not None
                else None
            ),
            is_practiced=bool(srs.get("is_practiced", False)),
        ),
        created_at=ensure_utc(doc["created_at"]) or utc_now(),
        updated_at=ensure_utc(doc["updated_at"]) or utc_now(),
    )


async def build_folder_lookup(
    db: AsyncDatabase[dict[str, Any]],
    user_id: ObjectId,
    folder_ids: set[ObjectId] | None = None,
) -> dict[str, dict[str, Any]]:
    query: dict[str, Any] = {"user_id": user_id}
    if folder_ids is not None:
        query["_id"] = {"$in": list(folder_ids)}
    docs = await db.folders.find(query, {"name": 1, "path_names": 1, "ancestors": 1}).to_list(
        length=None
    )
    return {str(d["_id"]): d for d in docs}


def _build_question_doc(
    user_id: ObjectId,
    folder_id: ObjectId,
    payload: McqQuestionPayload | QaQuestionPayload,
    now: Any,
) -> dict[str, Any]:
    doc: dict[str, Any] = {
        "user_id": user_id,
        "folder_id": folder_id,
        "type": payload.type,
        "srs": initial_srs_state(now),
        "created_at": now,
        "updated_at": now,
    }
    if isinstance(payload, McqQuestionPayload):
        doc["question_text"] = payload.question_text
        doc["options"] = [
            {
                "id": opt.id or f"opt_{uuid4().hex[:8]}",
                "text": opt.text,
                "is_correct": opt.is_correct,
                "explanation": opt.explanation,
            }
            for opt in payload.options
        ]
        doc["stem_normalized"] = normalize_stem(payload.question_text)
    else:
        doc["front"] = payload.front
        doc["back"] = payload.back
        doc["stem_normalized"] = normalize_stem(payload.front)
    doc["image_ids"] = extract_question_image_ids(doc)
    return doc


def _build_ancestor_deltas(
    folder_doc: dict[str, Any],
    total_delta: int = 0,
    due_delta: int = 0,
    practiced_delta: int = 0,
) -> list[FolderCountDelta]:
    ids = [folder_doc["_id"], *folder_doc.get("ancestors", [])]
    return [
        FolderCountDelta(
            folder_id=str(fid),
            total_delta=total_delta,
            due_delta=due_delta,
            practiced_delta=practiced_delta,
        )
        for fid in ids
    ]


async def create_question(
    db: AsyncDatabase[dict[str, Any]],
    user_id: ObjectId,
    payload: McqQuestionCreateRequest | QaQuestionCreateRequest,
) -> QuestionMutationResponse:
    folder_id = parse_object_id(payload.folder_id, "folder_id")
    folder_doc = await get_folder_doc_or_404(db, user_id, folder_id)
    now = utc_now()
    doc = _build_question_doc(user_id, folder_id, payload, now)
    res = await db.questions.insert_one(doc)
    doc["_id"] = res.inserted_id
    out = format_question(doc, {str(folder_id): folder_doc})
    deltas = _build_ancestor_deltas(folder_doc, total_delta=1, due_delta=1, practiced_delta=0)
    return QuestionMutationResponse(question=out, folder_deltas=deltas)


async def bulk_create_questions(
    db: AsyncDatabase[dict[str, Any]],
    user_id: ObjectId,
    folder_id_str: str,
    raw_items: list[dict[str, object]],
) -> BulkCreateResponse:
    folder_id = parse_object_id(folder_id_str, "folder_id")
    folder_doc = await get_folder_doc_or_404(db, user_id, folder_id)

    valid_items, errors = validate_question_items(raw_items)
    if errors:
        raise ValidationAppError(
            message=f"{len(errors)} validation error(s) found in question batch.",
            details=[e.model_dump() for e in errors],
            code="BULK_VALIDATION_FAILED",
        )

    now = utc_now()
    docs = [_build_question_doc(user_id, folder_id, item, now) for item in valid_items]
    res = await db.questions.insert_many(docs)
    for doc, oid in zip(docs, res.inserted_ids, strict=True):
        doc["_id"] = oid

    lookup = {str(folder_id): folder_doc}
    questions_out = [format_question(doc, lookup) for doc in docs]
    n = len(docs)
    deltas = _build_ancestor_deltas(folder_doc, total_delta=n, due_delta=n, practiced_delta=0)
    return BulkCreateResponse(inserted_count=n, questions=questions_out, folder_deltas=deltas)


async def get_question_by_id(
    db: AsyncDatabase[dict[str, Any]],
    user_id: ObjectId,
    question_id_str: str,
) -> QuestionOut:
    qid = parse_object_id(question_id_str, "question_id")
    doc = await db.questions.find_one({"_id": qid, "user_id": user_id})
    if doc is None:
        raise NotFoundError("Question not found")
    lookup = await build_folder_lookup(db, user_id, {doc["folder_id"]})
    return format_question(doc, lookup)


async def list_questions(
    db: AsyncDatabase[dict[str, Any]],
    user_id: ObjectId,
    *,
    folder_id: str | None = None,
    include_subfolders: bool = False,
    practiced_only: bool = False,
    due_only: bool = False,
    question_type: str | None = None,
    last_rating: str | None = None,
    search: str | None = None,
    page: int = 1,
    page_size: int = 25,
) -> QuestionListResponse:
    query: dict[str, Any] = {"user_id": user_id}
    now = utc_now()

    if folder_id:
        fid = parse_object_id(folder_id, "folder_id")
        await get_folder_doc_or_404(db, user_id, fid)
        if include_subfolders:
            fids = await get_subtree_folder_ids(db, user_id, fid)
            query["folder_id"] = {"$in": fids}
        else:
            query["folder_id"] = fid

    if practiced_only:
        query["srs.is_practiced"] = True
    if due_only:
        query["srs.next_due_at"] = {"$lte": now}
    if question_type in ("mcq", "qa"):
        query["type"] = question_type
    if last_rating in ("again", "hard", "medium", "easy"):
        query["srs.last_rating"] = last_rating
    if search and search.strip():
        pattern = re.escape(search.strip())
        query["$or"] = [
            {"question_text": {"$regex": pattern, "$options": "i"}},
            {"front": {"$regex": pattern, "$options": "i"}},
            {"back": {"$regex": pattern, "$options": "i"}},
            {"options.text": {"$regex": pattern, "$options": "i"}},
        ]

    total = await db.questions.count_documents(query)
    total_pages = max(1, math.ceil(total / page_size)) if total > 0 else 1
    skip = (page - 1) * page_size

    sort_spec = (
        [("srs.last_practiced_at", -1), ("updated_at", -1)]
        if practiced_only
        else [("created_at", -1)]
    )
    docs = (
        await db.questions.find(query)
        .sort(sort_spec)
        .skip(skip)
        .limit(page_size)
        .to_list(length=page_size)
    )
    folder_ids = {d["folder_id"] for d in docs}
    lookup = await build_folder_lookup(db, user_id, folder_ids) if folder_ids else {}
    return QuestionListResponse(
        items=[format_question(d, lookup) for d in docs],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
    )


async def update_question(
    db: AsyncDatabase[dict[str, Any]],
    user_id: ObjectId,
    question_id_str: str,
    payload: QuestionUpdateRequest,
    *,
    storage: ImageStorageBackend | None = None,
    settings: Settings | None = None,
) -> QuestionMutationResponse:
    qid = parse_object_id(question_id_str, "question_id")
    existing = await db.questions.find_one({"_id": qid, "user_id": user_id})
    if existing is None:
        raise NotFoundError("Question not found")

    old_image_ids = set(existing.get("image_ids") or extract_question_image_ids(existing))
    old_folder_id = existing["folder_id"]
    target_folder_id = old_folder_id
    updates: dict[str, Any] = {"updated_at": utc_now()}

    if payload.folder_id and payload.folder_id != str(old_folder_id):
        target_folder_id = parse_object_id(payload.folder_id, "folder_id")
        await get_folder_doc_or_404(db, user_id, target_folder_id)
        updates["folder_id"] = target_folder_id

    if existing["type"] == "mcq":
        if payload.question_text is not None:
            updates["question_text"] = payload.question_text
            updates["stem_normalized"] = normalize_stem(payload.question_text)
        if payload.options is not None:
            validated_opts = [McqOptionIn.model_validate(o.model_dump()) for o in payload.options]
            updates["options"] = [
                {
                    "id": o.id or f"opt_{uuid4().hex[:8]}",
                    "text": o.text,
                    "is_correct": o.is_correct,
                    "explanation": o.explanation,
                }
                for o in validated_opts
            ]
    elif existing["type"] == "qa":
        if payload.front is not None:
            updates["front"] = payload.front
            updates["stem_normalized"] = normalize_stem(payload.front)
        if payload.back is not None:
            updates["back"] = payload.back
    else:
        raise AppError("Unknown question type", status_code=400)

    merged_preview = {**existing, **updates}
    new_image_ids = extract_question_image_ids(merged_preview)
    updates["image_ids"] = new_image_ids

    await db.questions.update_one({"_id": qid, "user_id": user_id}, {"$set": updates})
    updated = await db.questions.find_one({"_id": qid, "user_id": user_id})
    assert updated is not None

    removed_image_ids = old_image_ids - set(new_image_ids)
    if removed_image_ids and storage is not None and settings is not None:
        await cleanup_unreferenced_images(db, storage, settings, user_id, removed_image_ids)

    folder_ids = {old_folder_id, target_folder_id}
    lookup = await build_folder_lookup(db, user_id, folder_ids)
    deltas: list[FolderCountDelta] = []
    if target_folder_id != old_folder_id:
        srs = existing.get("srs") or {}
        due_val = 1 if is_due(srs.get("next_due_at")) else 0
        prac_val = 1 if srs.get("is_practiced") else 0
        old_doc = lookup.get(str(old_folder_id))
        new_doc = lookup.get(str(target_folder_id))
        if old_doc:
            deltas.extend(
                _build_ancestor_deltas(old_doc, -1, -due_val, -prac_val)
            )
        if new_doc:
            deltas.extend(
                _build_ancestor_deltas(new_doc, 1, due_val, prac_val)
            )

    return QuestionMutationResponse(
        question=format_question(updated, lookup),
        folder_deltas=deltas,
    )


async def bulk_move_questions(
    db: AsyncDatabase[dict[str, Any]],
    user_id: ObjectId,
    question_ids: list[str],
    target_folder_id_str: str,
) -> BulkMoveQuestionsResponse:
    """Move 1–200 owned cards into another owned folder and return exact ancestor deltas."""
    target_folder_id = parse_object_id(target_folder_id_str, "target_folder_id")
    target_doc = await get_folder_doc_or_404(db, user_id, target_folder_id)

    unique_oids: list[ObjectId] = []
    seen: set[ObjectId] = set()
    for raw_id in question_ids:
        oid = parse_object_id(raw_id, "question_id")
        if oid not in seen:
            seen.add(oid)
            unique_oids.append(oid)

    existing_docs = await db.questions.find(
        {"_id": {"$in": unique_oids}, "user_id": user_id},
        {"_id": 1, "folder_id": 1, "srs": 1},
    ).to_list(length=len(unique_oids))

    if len(existing_docs) != len(unique_oids):
        raise NotFoundError("One or more cards could not be found.")

    to_move = [d for d in existing_docs if d["folder_id"] != target_folder_id]
    skipped_count = len(existing_docs) - len(to_move)

    if not to_move:
        return BulkMoveQuestionsResponse(
            moved_count=0,
            skipped_count=skipped_count,
            target_folder_id=str(target_folder_id),
            folder_deltas=[],
        )

    move_oids = [d["_id"] for d in to_move]
    await db.questions.update_many(
        {"_id": {"$in": move_oids}, "user_id": user_id},
        {"$set": {"folder_id": target_folder_id, "updated_at": utc_now()}},
    )

    affected_folder_ids = {d["folder_id"] for d in to_move} | {target_folder_id}
    lookup = await build_folder_lookup(db, user_id, affected_folder_ids)

    delta_acc: dict[str, list[int]] = defaultdict(lambda: [0, 0, 0])
    target_ancestors = [target_doc["_id"], *target_doc.get("ancestors", [])]
    for doc in to_move:
        srs = doc.get("srs") or {}
        due_val = 1 if is_due(srs.get("next_due_at")) else 0
        prac_val = 1 if srs.get("is_practiced") else 0

        old_doc = lookup.get(str(doc["folder_id"]))
        if old_doc:
            for fid in [old_doc["_id"], *old_doc.get("ancestors", [])]:
                acc = delta_acc[str(fid)]
                acc[0] -= 1
                acc[1] -= due_val
                acc[2] -= prac_val

        for fid in target_ancestors:
            acc = delta_acc[str(fid)]
            acc[0] += 1
            acc[1] += due_val
            acc[2] += prac_val

    deltas = [
        FolderCountDelta(
            folder_id=fid,
            total_delta=vals[0],
            due_delta=vals[1],
            practiced_delta=vals[2],
        )
        for fid, vals in delta_acc.items()
        if vals[0] != 0 or vals[1] != 0 or vals[2] != 0
    ]

    return BulkMoveQuestionsResponse(
        moved_count=len(to_move),
        skipped_count=skipped_count,
        target_folder_id=str(target_folder_id),
        folder_deltas=deltas,
    )


async def delete_question(
    db: AsyncDatabase[dict[str, Any]],
    user_id: ObjectId,
    question_id_str: str,
    *,
    storage: ImageStorageBackend | None = None,
    settings: Settings | None = None,
) -> QuestionDeleteResponse:
    qid = parse_object_id(question_id_str, "question_id")
    existing = await db.questions.find_one({"_id": qid, "user_id": user_id})
    if existing is None:
        raise NotFoundError("Question not found")

    old_image_ids = list(existing.get("image_ids") or extract_question_image_ids(existing))
    folder_doc = await db.folders.find_one({"_id": existing["folder_id"], "user_id": user_id})
    await db.questions.delete_one({"_id": qid, "user_id": user_id})
    await db.question_ai_responses.delete_many({"user_id": user_id, "question_id": qid})
    await db.revision_sessions.update_many(
        {"user_id": user_id, "status": "active"},
        {"$pull": {"queue": {"question_id": qid}}},
    )

    if old_image_ids and storage is not None and settings is not None:
        await cleanup_unreferenced_images(db, storage, settings, user_id, old_image_ids)

    deltas: list[FolderCountDelta] = []
    if folder_doc:
        srs = existing.get("srs") or {}
        due_val = 1 if is_due(srs.get("next_due_at")) else 0
        prac_val = 1 if srs.get("is_practiced") else 0
        deltas = _build_ancestor_deltas(folder_doc, -1, -due_val, -prac_val)

    return QuestionDeleteResponse(deleted_id=str(qid), folder_deltas=deltas)


async def fetch_recent_stems(
    db: AsyncDatabase[dict[str, Any]],
    user_id: ObjectId,
    folder_id: ObjectId,
    limit: int = 50,
) -> list[str]:
    docs = (
        await db.questions.find(
            {"user_id": user_id, "folder_id": folder_id},
            {"type": 1, "question_text": 1, "front": 1},
        )
        .sort("created_at", -1)
        .limit(limit)
        .to_list(length=limit)
    )
    return [_extract_stem(d) for d in docs if _extract_stem(d).strip()]
