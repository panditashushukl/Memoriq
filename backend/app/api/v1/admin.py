from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query, Request
from pymongo.asynchronous.database import AsyncDatabase

from app.api.v1.auth import get_client_ip
from app.core.config import Settings, get_settings
from app.core.database import get_db
from app.core.deps import require_admin
from app.schemas.admin import (
    AdminOverviewOut,
    AdminQuestionListResponse,
    AdminResetPasswordRequest,
    AdminUserFoldersResponse,
    AdminUserListResponse,
)
from app.schemas.common import MessageResponse
from app.services import admin_service

router = APIRouter(prefix="/admin", tags=["admin"])


@router.get("/overview", response_model=AdminOverviewOut)
async def admin_overview(
    request: Request,
    admin_user: dict[str, Any] = Depends(require_admin),
    db: AsyncDatabase[dict[str, Any]] = Depends(get_db),
) -> AdminOverviewOut:
    return await admin_service.get_admin_overview(
        db, admin_user["_id"], get_client_ip(request)
    )


@router.get("/users", response_model=AdminUserListResponse)
async def admin_list_users(
    request: Request,
    search: str | None = Query(default=None, max_length=120),
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=20, ge=1, le=100),
    admin_user: dict[str, Any] = Depends(require_admin),
    db: AsyncDatabase[dict[str, Any]] = Depends(get_db),
) -> AdminUserListResponse:
    return await admin_service.list_admin_users(
        db,
        admin_user["_id"],
        get_client_ip(request),
        search=search,
        page=page,
        limit=limit,
    )


@router.get("/users/{user_id}/folders", response_model=AdminUserFoldersResponse)
async def admin_user_folders(
    user_id: str,
    request: Request,
    admin_user: dict[str, Any] = Depends(require_admin),
    db: AsyncDatabase[dict[str, Any]] = Depends(get_db),
) -> AdminUserFoldersResponse:
    return await admin_service.get_admin_user_folders(
        db, admin_user["_id"], get_client_ip(request), user_id
    )


@router.get(
    "/users/{user_id}/folders/{folder_id}/questions",
    response_model=AdminQuestionListResponse,
)
async def admin_user_folder_questions(
    user_id: str,
    folder_id: str,
    request: Request,
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=25, ge=1, le=100),
    admin_user: dict[str, Any] = Depends(require_admin),
    db: AsyncDatabase[dict[str, Any]] = Depends(get_db),
) -> AdminQuestionListResponse:
    return await admin_service.get_admin_user_folder_questions(
        db,
        admin_user["_id"],
        get_client_ip(request),
        user_id,
        folder_id,
        page=page,
        limit=limit,
    )


@router.get("/questions", response_model=AdminQuestionListResponse)
async def admin_list_questions(
    request: Request,
    search: str | None = Query(default=None, max_length=200),
    type: str | None = Query(default=None, pattern="^(mcq|qa)$"),
    user_id: str | None = Query(default=None, max_length=40),
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=25, ge=1, le=100),
    admin_user: dict[str, Any] = Depends(require_admin),
    db: AsyncDatabase[dict[str, Any]] = Depends(get_db),
) -> AdminQuestionListResponse:
    return await admin_service.list_admin_questions(
        db,
        admin_user["_id"],
        get_client_ip(request),
        search=search,
        question_type=type,
        user_id_str=user_id,
        page=page,
        limit=limit,
    )


@router.post("/users/{user_id}/reset-password", response_model=MessageResponse)
async def admin_reset_password(
    user_id: str,
    payload: AdminResetPasswordRequest,
    request: Request,
    admin_user: dict[str, Any] = Depends(require_admin),
    db: AsyncDatabase[dict[str, Any]] = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> MessageResponse:
    email = await admin_service.admin_reset_user_password(
        db,
        settings,
        admin_user["_id"],
        get_client_ip(request),
        user_id,
        payload.new_password,
    )
    return MessageResponse(
        message=f"Password reset for {email}. All existing sessions have been signed out."
    )


@router.post("/users/{user_id}/send-reset-link", response_model=MessageResponse)
async def admin_send_password_reset_link(
    user_id: str,
    request: Request,
    admin_user: dict[str, Any] = Depends(require_admin),
    db: AsyncDatabase[dict[str, Any]] = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> MessageResponse:
    email = await admin_service.admin_send_reset_link(
        db,
        request.app.state.email_sender,
        settings,
        admin_user["_id"],
        get_client_ip(request),
        user_id,
    )
    return MessageResponse(message=f"A password reset link has been emailed to {email}.")

