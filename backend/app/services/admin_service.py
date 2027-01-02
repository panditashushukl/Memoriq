from __future__ import annotations

import math
import re
from typing import Any

from bson import ObjectId
from pymongo.asynchronous.database import AsyncDatabase

from app.core.config import Settings
from app.core.deps import parse_object_id
from app.core.errors import AppError, NotFoundError
from app.core.logging import request_id_var
from app.core.password_policy import validate_password_strength
from app.core.security import ensure_utc, hash_password, utc_now
from app.schemas.admin import (
    AdminOverviewOut,
    AdminQuestionItem,
    AdminQuestionListResponse,
    AdminUserFoldersResponse,
    AdminUserListResponse,
    AdminUserSummary,
)
from app.services.email_service import EmailSenderProtocol
from app.services.folder_service import list_folders_with_stats
from app.services.question_service import format_question

_USER_SAFE_PROJECTION = {"password_hash": 0}


async def record_admin_audit(
    db: AsyncDatabase[dict[str, Any]],
    *,
    admin_id: ObjectId,
    action: str,
    ip_address: str | None,
    target_user_id: ObjectId | None = None,
    metadata: dict[str, Any] | None = None,
) -> None:
    await db.admin_audit_logs.insert_one(
        {
            "admin_id": admin_id,
            "action": action,
            "target_user_id": target_user_id,
            "request_id": request_id_var.get(),
            "ip_address": ip_address,
            "metadata": metadata or {},
            "timestamp": utc_now(),
        }
    )


async def get_admin_overview(
    db: AsyncDatabase[dict[str, Any]],
    admin_id: ObjectId,
    ip_address: str | None,
) -> AdminOverviewOut:
    await record_admin_audit(db, admin_id=admin_id, action="view_overview", ip_address=ip_address)
    total_users = await db.users.count_documents({})
    active_users = await db.users.count_documents({"is_active": {"$ne": False}})
    total_folders = await db.folders.count_documents({})
    total_questions = await db.questions.count_documents({})
    mcq_count = await db.questions.count_documents({"type": "mcq"})
    qa_count = await db.questions.count_documents({"type": "qa"})
    total_reviews = await db.review_events.count_documents({})
    return AdminOverviewOut(
        total_users=total_users,
        active_users=active_users,
        total_folders=total_folders,
        total_questions=total_questions,
        mcq_count=mcq_count,
        qa_count=qa_count,
        total_reviews=total_reviews,
    )


async def _build_user_summary(
    db: AsyncDatabase[dict[str, Any]],
    user_doc: dict[str, Any],
    folder_counts: dict[str, int],
    q_stats: dict[str, tuple[int, int]],
    last_active_map: dict[str, Any],
) -> AdminUserSummary:
    uid_str = str(user_doc["_id"])
    q_total, practiced = q_stats.get(uid_str, (0, 0))
    role = user_doc.get("role", "user")
    if role not in ("user", "admin"):
        role = "user"
    return AdminUserSummary(
        id=uid_str,
        name=user_doc["name"],
        email=user_doc["email"],
        role=role,
        is_active=bool(user_doc.get("is_active", True)),
        created_at=ensure_utc(user_doc.get("created_at")) or utc_now(),
        folder_count=folder_counts.get(uid_str, 0),
        question_count=q_total,
        practiced_count=practiced,
        last_active_at=ensure_utc(last_active_map.get(uid_str) or user_doc.get("updated_at")),
    )


async def list_admin_users(
    db: AsyncDatabase[dict[str, Any]],
    admin_id: ObjectId,
    ip_address: str | None,
    *,
    search: str | None = None,
    page: int = 1,
    limit: int = 20,
) -> AdminUserListResponse:
    await record_admin_audit(
        db,
        admin_id=admin_id,
        action="list_users",
        ip_address=ip_address,
        metadata={"page": page, "limit": limit, "has_search": bool(search and search.strip())},
    )

    query: dict[str, Any] = {}
    if search and search.strip():
        pattern = re.escape(search.strip())
        query["$or"] = [
            {"name": {"$regex": pattern, "$options": "i"}},
            {"email": {"$regex": pattern, "$options": "i"}},
        ]

    total = await db.users.count_documents(query)
    total_pages = max(1, math.ceil(total / limit)) if total > 0 else 1
    skip = (page - 1) * limit

    user_docs = (
        await db.users.find(query, _USER_SAFE_PROJECTION)
        .sort("created_at", -1)
        .skip(skip)
        .limit(limit)
        .to_list(length=limit)
    )
    user_ids = [u["_id"] for u in user_docs]

    folder_counts: dict[str, int] = {}
    q_stats: dict[str, tuple[int, int]] = {}
    last_active_map: dict[str, Any] = {}

    if user_ids:
        async for row in await db.folders.aggregate(
            [
                {"$match": {"user_id": {"$in": user_ids}}},
                {"$group": {"_id": "$user_id", "count": {"$sum": 1}}},
            ]
        ):
            folder_counts[str(row["_id"])] = int(row["count"])

        async for row in await db.questions.aggregate(
            [
                {"$match": {"user_id": {"$in": user_ids}}},
                {
                    "$group": {
                        "_id": "$user_id",
                        "total": {"$sum": 1},
                        "practiced": {"$sum": {"$cond": [{"$eq": ["$srs.is_practiced", True]}, 1, 0]}},
                    }
                },
            ]
        ):
            q_stats[str(row["_id"])] = (int(row["total"]), int(row["practiced"]))

        async for row in await db.review_events.aggregate(
            [
                {"$match": {"user_id": {"$in": user_ids}}},
                {"$group": {"_id": "$user_id", "last": {"$max": "$created_at"}}},
            ]
        ):
            last_active_map[str(row["_id"])] = row["last"]

    items = [
        await _build_user_summary(db, doc, folder_counts, q_stats, last_active_map)
        for doc in user_docs
    ]
    return AdminUserListResponse(
        items=items,
        total=total,
        page=page,
        limit=limit,
        total_pages=total_pages,
    )


async def get_admin_user_folders(
    db: AsyncDatabase[dict[str, Any]],
    admin_id: ObjectId,
    ip_address: str | None,
    target_user_id_str: str,
) -> AdminUserFoldersResponse:
    target_uid = parse_object_id(target_user_id_str, "user_id")
    user_doc = await db.users.find_one({"_id": target_uid}, _USER_SAFE_PROJECTION)
    if user_doc is None:
        raise NotFoundError("User not found.")

    await record_admin_audit(
        db,
        admin_id=admin_id,
        action="inspect_user_folders",
        target_user_id=target_uid,
        ip_address=ip_address,
    )

    folder_resp = await list_folders_with_stats(db, target_uid)
    total_q = await db.questions.count_documents({"user_id": target_uid})
    practiced_q = await db.questions.count_documents(
        {"user_id": target_uid, "srs.is_practiced": True}
    )
    last_rev = await db.review_events.find_one(
        {"user_id": target_uid},
        {"created_at": 1},
        sort=[("created_at", -1)],
    )
    uid_str = str(target_uid)
    summary = await _build_user_summary(
        db,
        user_doc,
        {uid_str: len(folder_resp.folders)},
        {uid_str: (total_q, practiced_q)},
        {uid_str: last_rev["created_at"]} if last_rev else {},
    )
    return AdminUserFoldersResponse(
        user=summary,
        folders=folder_resp.folders,
        tree=folder_resp.tree,
    )


async def get_admin_user_folder_questions(
    db: AsyncDatabase[dict[str, Any]],
    admin_id: ObjectId,
    ip_address: str | None,
    target_user_id_str: str,
    folder_id_str: str,
    *,
    page: int = 1,
    limit: int = 25,
) -> AdminQuestionListResponse:
    target_uid = parse_object_id(target_user_id_str, "user_id")
    folder_id = parse_object_id(folder_id_str, "folder_id")

    user_doc = await db.users.find_one({"_id": target_uid}, _USER_SAFE_PROJECTION)
    if user_doc is None:
        raise NotFoundError("User not found.")
    folder_doc = await db.folders.find_one({"_id": folder_id, "user_id": target_uid})
    if folder_doc is None:
        raise NotFoundError("Folder not found.")

    await record_admin_audit(
        db,
        admin_id=admin_id,
        action="inspect_user_folder_questions",
        target_user_id=target_uid,
        ip_address=ip_address,
        metadata={"folder_id": str(folder_id), "page": page},
    )

    query: dict[str, Any] = {"user_id": target_uid, "folder_id": folder_id}
    total = await db.questions.count_documents(query)
    total_pages = max(1, math.ceil(total / limit)) if total > 0 else 1
    skip = (page - 1) * limit

    docs = (
        await db.questions.find(query)
        .sort("created_at", -1)
        .skip(skip)
        .limit(limit)
        .to_list(length=limit)
    )
    lookup = {str(folder_id): folder_doc}
    items: list[AdminQuestionItem] = []
    for d in docs:
        q_out = format_question(d, lookup)
        items.append(
            AdminQuestionItem(
                **q_out.model_dump(),
                owner_id=str(target_uid),
                owner_name=user_doc["name"],
                owner_email=user_doc["email"],
            )
        )
    path_names = folder_doc.get("path_names") or [folder_doc["name"]]
    return AdminQuestionListResponse(
        items=items,
        total=total,
        page=page,
        limit=limit,
        total_pages=total_pages,
        folder_name=folder_doc["name"],
        folder_breadcrumb=" > ".join(path_names),
    )


async def list_admin_questions(
    db: AsyncDatabase[dict[str, Any]],
    admin_id: ObjectId,
    ip_address: str | None,
    *,
    search: str | None = None,
    question_type: str | None = None,
    user_id_str: str | None = None,
    page: int = 1,
    limit: int = 25,
) -> AdminQuestionListResponse:
    target_uid = parse_object_id(user_id_str, "user_id") if user_id_str else None
    await record_admin_audit(
        db,
        admin_id=admin_id,
        action="search_questions",
        target_user_id=target_uid,
        ip_address=ip_address,
        metadata={"type": question_type or "all", "page": page, "has_search": bool(search and search.strip())},
    )

    query: dict[str, Any] = {}
    if target_uid is not None:
        query["user_id"] = target_uid
    if question_type in ("mcq", "qa"):
        query["type"] = question_type
    if search and search.strip():
        pattern = re.escape(search.strip())
        query["$or"] = [
            {"question_text": {"$regex": pattern, "$options": "i"}},
            {"front": {"$regex": pattern, "$options": "i"}},
            {"back": {"$regex": pattern, "$options": "i"}},
            {"options.text": {"$regex": pattern, "$options": "i"}},
        ]

    total = await db.questions.count_documents(query)
    total_pages = max(1, math.ceil(total / limit)) if total > 0 else 1
    skip = (page - 1) * limit

    docs = (
        await db.questions.find(query)
        .sort("created_at", -1)
        .skip(skip)
        .limit(limit)
        .to_list(length=limit)
    )
    owner_ids = list({d["user_id"] for d in docs})
    owners_by_id: dict[str, dict[str, Any]] = {}
    folder_lookup: dict[str, dict[str, Any]] = {}
    if owner_ids:
        owner_docs = await db.users.find(
            {"_id": {"$in": owner_ids}},
            {"name": 1, "email": 1},
        ).to_list(length=len(owner_ids))
        owners_by_id = {str(o["_id"]): o for o in owner_docs}
        folder_ids = list({d["folder_id"] for d in docs})
        f_docs = await db.folders.find(
            {"_id": {"$in": folder_ids}},
            {"name": 1, "path_names": 1, "ancestors": 1},
        ).to_list(length=len(folder_ids))
        folder_lookup = {str(f["_id"]): f for f in f_docs}

    items: list[AdminQuestionItem] = []
    for d in docs:
        owner = owners_by_id.get(str(d["user_id"]), {"name": "Unknown", "email": ""})
        q_out = format_question(d, folder_lookup)
        items.append(
            AdminQuestionItem(
                **q_out.model_dump(),
                owner_id=str(d["user_id"]),
                owner_name=owner["name"],
                owner_email=owner["email"],
            )
        )
    return AdminQuestionListResponse(
        items=items,
        total=total,
        page=page,
        limit=limit,
        total_pages=total_pages,
    )


async def admin_reset_user_password(
    db: AsyncDatabase[dict[str, Any]],
    settings: Settings,
    admin_id: ObjectId,
    ip_address: str | None,
    target_user_id_str: str,
    new_password: str,
) -> str:
    """Directly reset any user's password (strictly admin-only & audited)."""
    target_uid = parse_object_id(target_user_id_str, "user_id")
    user_doc = await db.users.find_one({"_id": target_uid}, {"name": 1, "email": 1})
    if user_doc is None:
        raise NotFoundError("User not found.")

    violations = validate_password_strength(
        new_password,
        name=user_doc.get("name"),
        email=user_doc.get("email"),
    )
    if violations:
        raise AppError(violations[0], status_code=422, code="WEAK_PASSWORD")

    await db.users.update_one(
        {"_id": target_uid},
        {
            "$set": {
                "password_hash": hash_password(new_password, settings.password_pepper),
                "failed_login_attempts": 0,
                "locked_until": None,
                "active_refresh_token_id": None,
                "active_refresh_family_id": None,
                "refresh_token_updated_at": None,
                "updated_at": utc_now(),
            },
            "$inc": {"token_version": 1},
        },
    )
    await db.refresh_tokens.update_many(
        {"user_id": target_uid},
        {"$set": {"revoked": True}},
    )
    await db.password_reset_tokens.update_many(
        {"user_id": target_uid, "used": False},
        {"$set": {"used": True}},
    )
    await record_admin_audit(
        db,
        admin_id=admin_id,
        action="admin_reset_password",
        target_user_id=target_uid,
        ip_address=ip_address,
    )
    return str(user_doc["email"])


async def admin_send_reset_link(
    db: AsyncDatabase[dict[str, Any]],
    email_sender: EmailSenderProtocol,
    settings: Settings,
    admin_id: ObjectId,
    ip_address: str | None,
    target_user_id_str: str,
) -> str:
    """Email a single-use password reset link to any user via Gmail SMTP (admin-only & audited)."""
    from app.api.v1.auth import create_and_send_reset_link

    target_uid = parse_object_id(target_user_id_str, "user_id")
    user_doc = await db.users.find_one({"_id": target_uid}, {"_id": 1, "name": 1, "email": 1})
    if user_doc is None:
        raise NotFoundError("User not found.")

    sent = await create_and_send_reset_link(db, email_sender, settings, user_doc)
    await record_admin_audit(
        db,
        admin_id=admin_id,
        action="admin_send_reset_link",
        target_user_id=target_uid,
        ip_address=ip_address,
        metadata={"email_sent": int(sent)},
    )
    if not sent:
        raise AppError(
            "Email delivery is not configured or failed. Set SMTP_USERNAME and SMTP_APP_PASSWORD in your server environment.",
            status_code=503,
            code="EMAIL_DELIVERY_FAILED",
        )
    return str(user_doc["email"])

