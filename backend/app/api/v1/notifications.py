from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query, status
from fastapi.responses import StreamingResponse
from pymongo.asynchronous.database import AsyncDatabase

from app.core.database import get_db
from app.core.deps import get_current_user
from app.schemas.notification import (
    NotificationListResponse,
    NotificationOut,
    UnreadCountResponse,
)
from app.services import notification_service

router = APIRouter(prefix="/notifications", tags=["notifications"])


@router.get("", response_model=NotificationListResponse)
async def get_notifications(
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=20, ge=1, le=50),
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncDatabase[dict[str, Any]] = Depends(get_db),
) -> NotificationListResponse:
    return await notification_service.list_notifications(
        db, current_user["_id"], page=page, limit=limit
    )


@router.get("/stream")
async def stream_notifications(
    current_user: dict[str, Any] = Depends(get_current_user),
) -> StreamingResponse:
    return StreamingResponse(
        notification_service.stream_user_notifications(str(current_user["_id"])),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.patch("/{notification_id}/read", response_model=NotificationOut)
async def mark_read(
    notification_id: str,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncDatabase[dict[str, Any]] = Depends(get_db),
) -> NotificationOut:
    return await notification_service.mark_notification_read(
        db, current_user["_id"], notification_id
    )


@router.post("/read-all", response_model=UnreadCountResponse)
async def mark_all_read(
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncDatabase[dict[str, Any]] = Depends(get_db),
) -> UnreadCountResponse:
    await notification_service.mark_all_notifications_read(db, current_user["_id"])
    return UnreadCountResponse(unread_count=0)


@router.delete("/{notification_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_notification(
    notification_id: str,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncDatabase[dict[str, Any]] = Depends(get_db),
) -> None:
    await notification_service.delete_notification(
        db, current_user["_id"], notification_id
    )
