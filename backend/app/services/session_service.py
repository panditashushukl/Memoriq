from __future__ import annotations

import random
from datetime import datetime
from typing import Any

from bson import ObjectId
from pymongo.asynchronous.database import AsyncDatabase
from pymongo.errors import DuplicateKeyError

from app.core.deps import parse_object_id
from app.core.errors import AppError, NotFoundError
from app.core.security import ensure_utc, utc_now
from app.schemas.common import FolderCountDelta
from app.schemas.question import SrsStateOut
from app.schemas.session import (
    QueueItemOut,
    ReviewRequest,
    ReviewResponse,
    ScheduleOptionOut,
    ScheduleOptionsOut,
    SessionCreateRequest,
    SessionHydratedResponse,
    SessionOut,
)
from app.services.folder_service import get_folder_doc_or_404, get_subtree_folder_ids
from app.services.question_service import build_folder_lookup, format_question
from app.services.srs import (
    apply_srs_rating,
    format_interval_seconds,
    is_due,
    roll_schedule_options,
)


def _to_schedule_options_out(raw: dict[str, Any] | None) -> ScheduleOptionsOut | None:
    if not raw or not all(k in raw for k in ("again", "hard", "medium", "easy")):
        return None
    return ScheduleOptionsOut(
        again=ScheduleOptionOut(
            seconds=int(raw["again"]["seconds"]),
            label=str(raw["again"]["label"]),
        ),
        hard=ScheduleOptionOut(
            seconds=int(raw["hard"]["seconds"]),
            label=str(raw["hard"]["label"]),
        ),
        medium=ScheduleOptionOut(
            seconds=int(raw["medium"]["seconds"]),
            label=str(raw["medium"]["label"]),
        ),
        easy=ScheduleOptionOut(
            seconds=int(raw["easy"]["seconds"]),
            label=str(raw["easy"]["label"]),
        ),
    )


def _sort_pending_queue(queue: list[dict[str, Any]], now: datetime) -> list[dict[str, Any]]:
    """Order active items so due requeued/pending items appear first by scheduled_for."""
    active = [item for item in queue if item.get("status") != "done"]
    due_now_items = [
        item for item in active if (ensure_utc(item["scheduled_for"]) or now) <= now
    ]
    future_items = [
        item for item in active if (ensure_utc(item["scheduled_for"]) or now) > now
    ]
    # Requeued items whose timer elapsed surface first so short intervals loop back promptly
    due_now_items.sort(
        key=lambda i: (
            0 if i.get("status") == "requeued" else 1,
            ensure_utc(i["scheduled_for"]) or now,
        )
    )
    future_items.sort(key=lambda i: ensure_utc(i["scheduled_for"]) or now)
    return [*due_now_items, *future_items]


def format_session(doc: dict[str, Any], now: datetime | None = None) -> SessionOut:
    ts = ensure_utc(now) or utc_now()
    raw_queue: list[dict[str, Any]] = doc.get("queue", [])
    queue_out = [
        QueueItemOut(
            question_id=str(item["question_id"]),
            scheduled_for=ensure_utc(item["scheduled_for"]) or ts,
            status=item["status"],
            attempts=int(item.get("attempts", 0)),
            last_rating=item.get("last_rating"),
            schedule_options=_to_schedule_options_out(item.get("schedule_options")),
        )
        for item in raw_queue
    ]
    remaining = sum(1 for item in queue_out if item.status != "done")
    due_now_count = sum(
        1 for item in queue_out if item.status != "done" and item.scheduled_for <= ts
    )
    return SessionOut(
        id=str(doc["_id"]),
        scope=doc["scope"],
        target_folder_id=str(doc["target_folder_id"]) if doc.get("target_folder_id") else None,
        target_folder_name=doc.get("target_folder_name"),
        include_subfolders=bool(doc.get("include_subfolders", True)),
        queue=queue_out,
        cursor=int(doc.get("cursor", 0)),
        completed_count=int(doc.get("completed_count", 0)),
        total_initial_count=int(doc.get("total_initial_count", len(queue_out))),
        remaining_count=remaining,
        due_now_in_session=due_now_count,
        status=doc["status"],
        created_at=ensure_utc(doc["created_at"]) or ts,
        updated_at=ensure_utc(doc["updated_at"]) or ts,
    )


async def _ensure_schedule_options_on_items(
    db: AsyncDatabase[dict[str, Any]],
    user_id: ObjectId,
    session_doc: dict[str, Any],
    target_items: list[dict[str, Any]],
) -> None:
    """Guarantee every served queue item has persisted server-rolled schedule_options."""
    changed = False
    for item in target_items:
        if _to_schedule_options_out(item.get("schedule_options")) is None:
            item["schedule_options"] = roll_schedule_options()
            changed = True
    if changed:
        await db.revision_sessions.update_one(
            {"_id": session_doc["_id"], "user_id": user_id},
            {"$set": {"queue": session_doc["queue"], "updated_at": utc_now()}},
        )


async def hydrate_session(
    db: AsyncDatabase[dict[str, Any]],
    user_id: ObjectId,
    session_doc: dict[str, Any],
    *,
    batch_size: int = 20,
    exclude_ids: set[str] | None = None,
) -> SessionHydratedResponse:
    now = utc_now()
    ordered = _sort_pending_queue(session_doc.get("queue", []), now)
    excluded = exclude_ids or set()
    candidates = [item for item in ordered if str(item["question_id"]) not in excluded]
    slice_items = candidates[:batch_size]
    has_more = len(candidates) > batch_size

    if slice_items:
        await _ensure_schedule_options_on_items(db, user_id, session_doc, slice_items)

    q_ids = [item["question_id"] for item in slice_items]
    questions_by_id: dict[str, dict[str, Any]] = {}
    if q_ids:
        docs = await db.questions.find(
            {"user_id": user_id, "_id": {"$in": q_ids}}
        ).to_list(length=len(q_ids))
        for d in docs:
            questions_by_id[str(d["_id"])] = d

    folder_ids = {d["folder_id"] for d in questions_by_id.values()}
    lookup = await build_folder_lookup(db, user_id, folder_ids) if folder_ids else {}

    hydrated_questions = []
    schedule_map: dict[str, ScheduleOptionsOut] = {}
    for item in slice_items:
        qid_str = str(item["question_id"])
        if qid_str in questions_by_id:
            hydrated_questions.append(format_question(questions_by_id[qid_str], lookup))
            opts = _to_schedule_options_out(item.get("schedule_options"))
            if opts is not None:
                schedule_map[qid_str] = opts

    return SessionHydratedResponse(
        session=format_session(session_doc, now),
        questions=hydrated_questions,
        schedule_options_by_question=schedule_map,
        has_more=has_more,
    )


async def create_or_resume_session(
    db: AsyncDatabase[dict[str, Any]],
    user_id: ObjectId,
    payload: SessionCreateRequest,
) -> SessionHydratedResponse:
    now = utc_now()
    target_folder_id: ObjectId | None = None
    target_folder_name: str | None = None

    if payload.scope == "folder":
        if not payload.target_folder_id:
            raise AppError("Please select a folder to revise.", status_code=400)
        target_folder_id = parse_object_id(payload.target_folder_id, "target_folder_id")
        folder_doc = await get_folder_doc_or_404(db, user_id, target_folder_id)
        target_folder_name = " > ".join(folder_doc.get("path_names") or [folder_doc["name"]])

        if payload.resume_existing:
            existing = await db.revision_sessions.find_one(
                {
                    "user_id": user_id,
                    "status": "active",
                    "scope": "folder",
                    "target_folder_id": target_folder_id,
                    "include_subfolders": payload.include_subfolders,
                },
                sort=[("updated_at", -1)],
            )
            if existing and any(i.get("status") != "done" for i in existing.get("queue", [])):
                return await hydrate_session(db, user_id, existing, batch_size=payload.batch_size)

    elif payload.scope == "all" and payload.resume_existing:
        existing = await db.revision_sessions.find_one(
            {"user_id": user_id, "status": "active", "scope": "all"},
            sort=[("updated_at", -1)],
        )
        if existing and any(i.get("status") != "done" for i in existing.get("queue", [])):
            return await hydrate_session(db, user_id, existing, batch_size=payload.batch_size)

    # Resolve folder scope (no fixed upper card ceiling — loads full scope into queue)
    q_filter: dict[str, Any] = {"user_id": user_id}
    if payload.scope == "folder" and target_folder_id is not None:
        if payload.include_subfolders:
            fids = await get_subtree_folder_ids(db, user_id, target_folder_id)
            q_filter["folder_id"] = {"$in": fids}
        else:
            q_filter["folder_id"] = target_folder_id

    elif payload.scope == "random_folder":
        due_pipeline = [
            {"$match": {"user_id": user_id, "srs.next_due_at": {"$lte": now}}},
            {"$group": {"_id": "$folder_id"}},
        ]
        due_rows = await (await db.questions.aggregate(due_pipeline)).to_list(length=None)
        candidate_folder_ids = [r["_id"] for r in due_rows]
        if not candidate_folder_ids:
            any_pipeline = [
                {"$match": {"user_id": user_id}},
                {"$group": {"_id": "$folder_id"}},
            ]
            any_rows = await (await db.questions.aggregate(any_pipeline)).to_list(length=None)
            candidate_folder_ids = [r["_id"] for r in any_rows]
        if not candidate_folder_ids:
            raise AppError(
                "No cards available yet. Create or import cards first.",
                status_code=400,
                code="NO_QUESTIONS",
            )
        chosen_fid = random.choice(candidate_folder_ids)
        chosen_doc = await db.folders.find_one({"_id": chosen_fid, "user_id": user_id})
        target_folder_id = chosen_fid
        target_folder_name = (
            " > ".join(chosen_doc.get("path_names") or [chosen_doc["name"]])
            if chosen_doc
            else "Random Folder"
        )
        q_filter["folder_id"] = chosen_fid

    # Prefer due questions; if none are due right now, include all cards in scope for voluntary study
    due_filter = {**q_filter, "srs.next_due_at": {"$lte": now}}
    q_docs = await db.questions.find(due_filter, {"_id": 1}).to_list(length=None)
    if not q_docs:
        q_docs = await db.questions.find(q_filter, {"_id": 1}).to_list(length=None)
    if not q_docs:
        raise AppError(
            "No cards available in the selected folder yet.",
            status_code=400,
            code="EMPTY_SCOPE",
        )

    random.shuffle(q_docs)
    queue_entries = [
        {
            "question_id": q["_id"],
            "scheduled_for": now,
            "status": "pending",
            "attempts": 0,
            "last_rating": None,
            "schedule_options": roll_schedule_options(),
        }
        for q in q_docs
    ]

    session_doc: dict[str, Any] = {
        "user_id": user_id,
        "scope": payload.scope,
        "target_folder_id": target_folder_id,
        "target_folder_name": target_folder_name,
        "include_subfolders": payload.include_subfolders,
        "queue": queue_entries,
        "cursor": 0,
        "completed_count": 0,
        "total_initial_count": len(queue_entries),
        "status": "active",
        "created_at": now,
        "updated_at": now,
    }
    res = await db.revision_sessions.insert_one(session_doc)
    session_doc["_id"] = res.inserted_id
    return await hydrate_session(db, user_id, session_doc, batch_size=payload.batch_size)


async def get_active_session(
    db: AsyncDatabase[dict[str, Any]],
    user_id: ObjectId,
    batch_size: int = 20,
) -> SessionHydratedResponse | None:
    session_doc = await db.revision_sessions.find_one(
        {"user_id": user_id, "status": "active"},
        sort=[("updated_at", -1)],
    )
    if session_doc is None:
        return None
    return await hydrate_session(db, user_id, session_doc, batch_size=batch_size)


async def get_session_by_id(
    db: AsyncDatabase[dict[str, Any]],
    user_id: ObjectId,
    session_id_str: str,
    batch_size: int = 20,
) -> SessionHydratedResponse:
    sid = parse_object_id(session_id_str, "session_id")
    session_doc = await db.revision_sessions.find_one({"_id": sid, "user_id": user_id})
    if session_doc is None:
        raise NotFoundError("Revision session not found.")
    return await hydrate_session(db, user_id, session_doc, batch_size=batch_size)


async def get_session_batch(
    db: AsyncDatabase[dict[str, Any]],
    user_id: ObjectId,
    session_id_str: str,
    *,
    limit: int = 20,
    exclude_ids: set[str] | None = None,
) -> SessionHydratedResponse:
    sid = parse_object_id(session_id_str, "session_id")
    session_doc = await db.revision_sessions.find_one({"_id": sid, "user_id": user_id})
    if session_doc is None:
        raise NotFoundError("Revision session not found.")
    return await hydrate_session(
        db, user_id, session_doc, batch_size=limit, exclude_ids=exclude_ids
    )


async def submit_review(
    db: AsyncDatabase[dict[str, Any]],
    user_id: ObjectId,
    session_id_str: str,
    payload: ReviewRequest,
) -> ReviewResponse:
    sid = parse_object_id(session_id_str, "session_id")
    qid = parse_object_id(payload.question_id, "question_id")
    now = utc_now()

    if not payload.revealed:
        raise AppError(
            "Please reveal the answer before rating this card.",
            status_code=400,
            code="CARD_NOT_REVEALED",
        )

    session_doc = await db.revision_sessions.find_one({"_id": sid, "user_id": user_id})
    if session_doc is None:
        raise NotFoundError("Revision session not found.")

    # Strict idempotency check via review_events unique index
    existing_event = await db.review_events.find_one(
        {"user_id": user_id, "client_event_id": payload.client_event_id}
    )
    if existing_event is not None:
        question_doc = await db.questions.find_one({"_id": qid, "user_id": user_id})
        srs_raw = (question_doc or {}).get("srs") or {}
        interval_sec = int(existing_event["interval_seconds"])
        matching_item = next(
            (i for i in session_doc.get("queue", []) if i["question_id"] == qid),
            None,
        )
        return ReviewResponse(
            idempotent_replay=True,
            question_id=str(qid),
            rating=existing_event["rating"],
            srs=SrsStateOut(
                next_due_at=ensure_utc(srs_raw.get("next_due_at")) or now,
                last_rating=srs_raw.get("last_rating"),
                times_practiced=int(srs_raw.get("times_practiced", 0)),
                last_practiced_at=ensure_utc(srs_raw.get("last_practiced_at")),
                last_interval_seconds=(
                    int(srs_raw["last_interval_seconds"])
                    if srs_raw.get("last_interval_seconds") is not None
                    else interval_sec
                ),
                is_practiced=bool(srs_raw.get("is_practiced", False)),
            ),
            interval_seconds=interval_sec,
            interval_label=format_interval_seconds(interval_sec),
            requeued=existing_event["rating"] in ("again", "hard"),
            requeue_at=(
                ensure_utc(existing_event["next_due_at"])
                if existing_event["rating"] in ("again", "hard")
                else None
            ),
            next_schedule_options=(
                _to_schedule_options_out(matching_item.get("schedule_options"))
                if matching_item and matching_item.get("status") != "done"
                else None
            ),
            session=format_session(session_doc, now),
            folder_deltas=[],
        )

    question_doc = await db.questions.find_one({"_id": qid, "user_id": user_id})
    if question_doc is None:
        raise NotFoundError("Card not found.")

    prev_srs = question_doc.get("srs") or {}
    was_due = is_due(prev_srs.get("next_due_at"), now)
    was_practiced = bool(prev_srs.get("is_practiced", False))

    # Look up server-rolled schedule_options stored on this session queue item
    queue: list[dict[str, Any]] = list(session_doc.get("queue", []))
    queue_item = next((i for i in queue if i["question_id"] == qid), None)
    preset_seconds: int | None = None
    if queue_item and isinstance(queue_item.get("schedule_options"), dict):
        opt = queue_item["schedule_options"].get(payload.rating)
        if isinstance(opt, dict) and isinstance(opt.get("seconds"), int):
            preset_seconds = opt["seconds"]

    result = apply_srs_rating(
        prev_srs,
        payload.rating,
        now=now,
        preset_interval_seconds=preset_seconds,
    )

    event_doc = {
        "user_id": user_id,
        "session_id": sid,
        "question_id": qid,
        "client_event_id": payload.client_event_id,
        "rating": payload.rating,
        "previous_rating": prev_srs.get("last_rating"),
        "next_due_at": result.next_due_at,
        "interval_seconds": result.interval_seconds,
        "created_at": now,
    }
    try:
        await db.review_events.insert_one(event_doc)
    except DuplicateKeyError:
        return await submit_review(db, user_id, session_id_str, payload)

    new_srs_dict = {
        "next_due_at": result.next_due_at,
        "last_rating": result.last_rating,
        "times_practiced": result.times_practiced,
        "last_practiced_at": result.last_practiced_at,
        "last_interval_seconds": result.interval_seconds,
        "is_practiced": True,
    }
    await db.questions.update_one(
        {"_id": qid, "user_id": user_id},
        {"$set": {"srs": new_srs_dict, "updated_at": now}},
    )

    # Update active session queue:
    # 'again' (30-60s) & 'hard' (5-10m) stay in queue with fresh schedule_options for next attempt
    # 'medium' (12-24h) & 'easy' (3-5d) are marked done
    next_opts_raw: dict[str, dict[str, Any]] | None = None
    if result.should_requeue:
        next_opts_raw = roll_schedule_options()

    matched = False
    for item in queue:
        if item["question_id"] == qid:
            matched = True
            item["attempts"] = int(item.get("attempts", 0)) + 1
            item["last_rating"] = payload.rating
            item["scheduled_for"] = result.next_due_at
            if result.should_requeue:
                item["status"] = "requeued"
                item["schedule_options"] = next_opts_raw
            else:
                item["status"] = "done"
                item["schedule_options"] = None
            break

    if not matched:
        queue.append(
            {
                "question_id": qid,
                "scheduled_for": result.next_due_at,
                "status": "requeued" if result.should_requeue else "done",
                "attempts": 1,
                "last_rating": payload.rating,
                "schedule_options": next_opts_raw,
            }
        )

    if result.should_requeue:
        requeued_item = next(i for i in queue if i["question_id"] == qid)
        queue = [i for i in queue if i["question_id"] != qid]
        queue.append(requeued_item)

    # Strictly keep session active until zero pending and zero requeued cards remain
    completed_count = sum(1 for i in queue if i.get("status") == "done")
    remaining = sum(1 for i in queue if i.get("status") != "done")
    new_status = "completed" if remaining == 0 else "active"
    new_cursor = int(session_doc.get("cursor", 0)) + 1

    await db.revision_sessions.update_one(
        {"_id": sid, "user_id": user_id},
        {
            "$set": {
                "queue": queue,
                "cursor": new_cursor,
                "completed_count": completed_count,
                "status": new_status,
                "updated_at": now,
            }
        },
    )
    updated_session = await db.revision_sessions.find_one({"_id": sid, "user_id": user_id})
    assert updated_session is not None

    folder_deltas: list[FolderCountDelta] = []
    folder_doc = await db.folders.find_one({"_id": question_doc["folder_id"], "user_id": user_id})
    if folder_doc:
        due_delta = -1 if was_due else 0
        practiced_delta = 1 if not was_practiced else 0
        if due_delta != 0 or practiced_delta != 0:
            for fid in [folder_doc["_id"], *folder_doc.get("ancestors", [])]:
                folder_deltas.append(
                    FolderCountDelta(
                        folder_id=str(fid),
                        total_delta=0,
                        due_delta=due_delta,
                        practiced_delta=practiced_delta,
                    )
                )

    return ReviewResponse(
        idempotent_replay=False,
        question_id=str(qid),
        rating=payload.rating,
        srs=SrsStateOut(
            next_due_at=result.next_due_at,
            last_rating=result.last_rating,
            times_practiced=result.times_practiced,
            last_practiced_at=result.last_practiced_at,
            last_interval_seconds=result.interval_seconds,
            is_practiced=True,
        ),
        interval_seconds=result.interval_seconds,
        interval_label=format_interval_seconds(result.interval_seconds),
        requeued=result.should_requeue,
        requeue_at=result.next_due_at if result.should_requeue else None,
        next_schedule_options=_to_schedule_options_out(next_opts_raw),
        session=format_session(updated_session, now),
        folder_deltas=folder_deltas,
    )


async def complete_session(
    db: AsyncDatabase[dict[str, Any]],
    user_id: ObjectId,
    session_id_str: str,
    status: str = "completed",
) -> SessionOut:
    sid = parse_object_id(session_id_str, "session_id")
    session_doc = await db.revision_sessions.find_one({"_id": sid, "user_id": user_id})
    if session_doc is None:
        raise NotFoundError("Revision session not found.")
    now = utc_now()
    await db.revision_sessions.update_one(
        {"_id": sid, "user_id": user_id},
        {"$set": {"status": status, "updated_at": now}},
    )
    updated = await db.revision_sessions.find_one({"_id": sid, "user_id": user_id})
    assert updated is not None
    return format_session(updated, now)
