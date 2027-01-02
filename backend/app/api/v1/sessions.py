from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query, status
from pymongo.asynchronous.database import AsyncDatabase

from app.core.database import get_db
from app.core.deps import get_current_user
from app.schemas.session import (
    ReviewRequest,
    ReviewResponse,
    SessionCompleteRequest,
    SessionCreateRequest,
    SessionHydratedResponse,
    SessionOut,
)
from app.services import session_service

router = APIRouter(prefix="/sessions", tags=["sessions"])


@router.post("", response_model=SessionHydratedResponse, status_code=status.HTTP_201_CREATED)
async def create_session(
    payload: SessionCreateRequest,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncDatabase[dict[str, Any]] = Depends(get_db),
) -> SessionHydratedResponse:
    return await session_service.create_or_resume_session(db, current_user["_id"], payload)


@router.get("/active", response_model=SessionHydratedResponse | None)
async def get_active_session(
    batch_size: int = Query(default=20, ge=1, le=50),
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncDatabase[dict[str, Any]] = Depends(get_db),
) -> SessionHydratedResponse | None:
    return await session_service.get_active_session(db, current_user["_id"], batch_size=batch_size)


@router.get("/{session_id}", response_model=SessionHydratedResponse)
async def get_session(
    session_id: str,
    batch_size: int = Query(default=20, ge=1, le=50),
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncDatabase[dict[str, Any]] = Depends(get_db),
) -> SessionHydratedResponse:
    return await session_service.get_session_by_id(
        db, current_user["_id"], session_id, batch_size=batch_size
    )


@router.get("/{session_id}/batch", response_model=SessionHydratedResponse)
async def get_session_batch(
    session_id: str,
    limit: int = Query(default=20, ge=1, le=50),
    exclude: str | None = Query(default=None, description="Comma-separated question IDs already cached on client."),
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncDatabase[dict[str, Any]] = Depends(get_db),
) -> SessionHydratedResponse:
    exclude_ids = {x.strip() for x in exclude.split(",") if x.strip()} if exclude else None
    return await session_service.get_session_batch(
        db, current_user["_id"], session_id, limit=limit, exclude_ids=exclude_ids
    )


@router.post("/{session_id}/review", response_model=ReviewResponse)
async def submit_review(
    session_id: str,
    payload: ReviewRequest,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncDatabase[dict[str, Any]] = Depends(get_db),
) -> ReviewResponse:
    return await session_service.submit_review(db, current_user["_id"], session_id, payload)


@router.post("/{session_id}/complete", response_model=SessionOut)
async def complete_session(
    session_id: str,
    payload: SessionCompleteRequest | None = None,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncDatabase[dict[str, Any]] = Depends(get_db),
) -> SessionOut:
    target_status = payload.status if payload else "completed"
    return await session_service.complete_session(
        db, current_user["_id"], session_id, status=target_status
    )
