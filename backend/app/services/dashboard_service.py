from __future__ import annotations

import random
from datetime import UTC, datetime
from typing import Any

from bson import ObjectId
from pymongo.asynchronous.database import AsyncDatabase

from app.core.security import utc_now
from app.schemas.dashboard import DashboardOut, RatingBreakdown
from app.services.folder_service import list_folders_with_stats
from app.services.question_service import build_folder_lookup, format_question
from app.services.session_service import format_session


async def get_dashboard(
    db: AsyncDatabase[dict[str, Any]],
    user_id: ObjectId,
) -> DashboardOut:
    now = utc_now()
    start_of_day = datetime(now.year, now.month, now.day, tzinfo=UTC)

    total_questions = await db.questions.count_documents({"user_id": user_id})
    due_now = await db.questions.count_documents(
        {"user_id": user_id, "srs.next_due_at": {"$lte": now}}
    )
    practiced_count = await db.questions.count_documents(
        {"user_id": user_id, "srs.is_practiced": True}
    )
    reviewed_today = await db.review_events.count_documents(
        {"user_id": user_id, "created_at": {"$gte": start_of_day}}
    )

    rating_pipeline: list[dict[str, Any]] = [
        {"$match": {"user_id": user_id}},
        {"$group": {"_id": "$srs.last_rating", "count": {"$sum": 1}}},
    ]
    breakdown = RatingBreakdown()
    async for row in await db.questions.aggregate(rating_pipeline):
        key = row["_id"]
        cnt = int(row["count"])
        if key == "again":
            breakdown.again = cnt
        elif key == "hard":
            breakdown.hard = cnt
        elif key == "medium":
            breakdown.medium = cnt
        elif key == "easy":
            breakdown.easy = cnt
        else:
            breakdown.unrated = cnt

    # Dynamic randomized preview of currently due cards
    due_docs = await (
        await db.questions.aggregate(
            [
                {"$match": {"user_id": user_id, "srs.next_due_at": {"$lte": now}}},
                {"$sample": {"size": 8}},
            ]
        )
    ).to_list(length=8)
    random.shuffle(due_docs)
    folder_ids = {d["folder_id"] for d in due_docs}
    lookup = await build_folder_lookup(db, user_id, folder_ids) if folder_ids else {}
    due_preview = [format_question(d, lookup) for d in due_docs]

    # Active revision session (if any)
    active_doc = await db.revision_sessions.find_one(
        {"user_id": user_id, "status": "active"},
        sort=[("updated_at", -1)],
    )
    active_session = format_session(active_doc, now) if active_doc else None

    folder_resp = await list_folders_with_stats(db, user_id)
    root_folders = [f for f in folder_resp.folders if f.parent_id is None]

    return DashboardOut(
        total_questions=total_questions,
        due_now=due_now,
        practiced_count=practiced_count,
        reviewed_today=reviewed_today,
        folder_count=len(folder_resp.folders),
        rating_breakdown=breakdown,
        active_session=active_session,
        due_preview=due_preview,
        root_folders=root_folders,
    )
