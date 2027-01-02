from __future__ import annotations

import asyncio
import json
import math
from collections import defaultdict
from collections.abc import AsyncIterator
from typing import Any

from bson import ObjectId
from pymongo.asynchronous.database import AsyncDatabase

from app.core.deps import parse_object_id
from app.core.errors import NotFoundError
from app.core.security import ensure_utc, utc_now
from app.schemas.notification import (
    NotificationListResponse,
    NotificationOut,
    NotificationType,
)


class NotificationBroker:
    """Lightweight per-user async pub/sub bus for real-time SSE notifications and job progress."""

    def __init__(self) -> None:
        self._subscribers: dict[str, set[asyncio.Queue[dict[str, Any]]]] = defaultdict(set)

    def subscribe(self, user_id: str) -> asyncio.Queue[dict[str, Any]]:
        q: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=100)
        self._subscribers[user_id].add(q)
        return q

    def unsubscribe(self, user_id: str, queue: asyncio.Queue[dict[str, Any]]) -> None:
        subs = self._subscribers.get(user_id)
        if not subs:
            return
        subs.discard(queue)
        if not subs:
            self._subscribers.pop(user_id, None)

    async def publish(self, user_id: str, event: str, data: dict[str, Any]) -> None:
        subs = self._subscribers.get(user_id)
        if not subs:
            return
        payload = {"event": event, "data": data}
        for q in list(subs):
            try:
                q.put_nowait(payload)
            except asyncio.QueueFull:
                # Drop oldest item so active clients stay fresh
                try:
                    q.get_nowait()
                    q.put_nowait(payload)
                except (asyncio.QueueEmpty, asyncio.QueueFull):
                    pass


notification_broker = NotificationBroker()


def format_notification(doc: dict[str, Any]) -> NotificationOut:
    return NotificationOut(
        id=str(doc["_id"]),
        type=doc.get("type", "system_info"),
        title=doc["title"],
        message=doc["message"],
        action_url=doc.get("action_url"),
        is_read=bool(doc.get("is_read", False)),
        created_at=ensure_utc(doc.get("created_at")) or utc_now(),
    )


async def create_notification(
    db: AsyncDatabase[dict[str, Any]],
    *,
    user_id: ObjectId,
    notif_type: NotificationType,
    title: str,
    message: str,
    action_url: str | None = None,
) -> NotificationOut:
    now = utc_now()
    doc: dict[str, Any] = {
        "user_id": user_id,
        "type": notif_type,
        "title": title,
        "message": message,
        "action_url": action_url,
        "is_read": False,
        "created_at": now,
    }
    res = await db.notifications.insert_one(doc)
    doc["_id"] = res.inserted_id
    out = format_notification(doc)
    unread_count = await db.notifications.count_documents({"user_id": user_id, "is_read": False})
    await notification_broker.publish(
        str(user_id),
        "notification",
        {"notification": out.model_dump(mode="json"), "unread_count": unread_count},
    )
    return out


async def list_notifications(
    db: AsyncDatabase[dict[str, Any]],
    user_id: ObjectId,
    *,
    page: int = 1,
    limit: int = 20,
) -> NotificationListResponse:
    query = {"user_id": user_id}
    total = await db.notifications.count_documents(query)
    unread_count = await db.notifications.count_documents({"user_id": user_id, "is_read": False})
    total_pages = max(1, math.ceil(total / limit)) if total > 0 else 1
    skip = (page - 1) * limit

    docs = (
        await db.notifications.find(query)
        .sort("created_at", -1)
        .skip(skip)
        .limit(limit)
        .to_list(length=limit)
    )
    return NotificationListResponse(
        items=[format_notification(d) for d in docs],
        total=total,
        unread_count=unread_count,
        page=page,
        limit=limit,
        total_pages=total_pages,
    )


async def mark_notification_read(
    db: AsyncDatabase[dict[str, Any]],
    user_id: ObjectId,
    notification_id_str: str,
) -> NotificationOut:
    nid = parse_object_id(notification_id_str, "notification_id")
    res = await db.notifications.update_one(
        {"_id": nid, "user_id": user_id},
        {"$set": {"is_read": True}},
    )
    if res.matched_count == 0:
        raise NotFoundError("Notification not found.")
    doc = await db.notifications.find_one({"_id": nid, "user_id": user_id})
    assert doc is not None
    return format_notification(doc)


async def mark_all_notifications_read(
    db: AsyncDatabase[dict[str, Any]],
    user_id: ObjectId,
) -> int:
    res = await db.notifications.update_many(
        {"user_id": user_id, "is_read": False},
        {"$set": {"is_read": True}},
    )
    return int(res.modified_count)


async def delete_notification(
    db: AsyncDatabase[dict[str, Any]],
    user_id: ObjectId,
    notification_id_str: str,
) -> None:
    nid = parse_object_id(notification_id_str, "notification_id")
    res = await db.notifications.delete_one({"_id": nid, "user_id": user_id})
    if res.deleted_count == 0:
        raise NotFoundError("Notification not found.")


async def stream_user_notifications(
    user_id_str: str,
    *,
    heartbeat_seconds: float = 20.0,
) -> AsyncIterator[str]:
    queue = notification_broker.subscribe(user_id_str)
    try:
        yield f"event: ready\ndata: {json.dumps({'connected': True})}\n\n"
        while True:
            try:
                msg = await asyncio.wait_for(queue.get(), timeout=heartbeat_seconds)
                event_name = msg["event"]
                data_json = json.dumps(msg["data"], default=str)
                yield f"event: {event_name}\ndata: {data_json}\n\n"
            except TimeoutError:
                yield ": keep-alive\n\n"
    except asyncio.CancelledError:
        return
    finally:
        notification_broker.unsubscribe(user_id_str, queue)
