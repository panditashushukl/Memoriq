from __future__ import annotations

from datetime import datetime
from typing import Literal

from app.schemas.common import ApiSchema

NotificationType = Literal[
    "ai_batch_ready",
    "ai_batch_failed",
    "anki_import_ready",
    "anki_import_failed",
    "system_info",
]


class NotificationOut(ApiSchema):
    id: str
    type: NotificationType
    title: str
    message: str
    action_url: str | None = None
    is_read: bool = False
    created_at: datetime


class NotificationListResponse(ApiSchema):
    items: list[NotificationOut]
    total: int
    unread_count: int
    page: int
    limit: int
    total_pages: int


class UnreadCountResponse(ApiSchema):
    unread_count: int
