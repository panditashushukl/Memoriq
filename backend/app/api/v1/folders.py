from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, status
from pymongo.asynchronous.database import AsyncDatabase

from app.api.v1.images import get_image_storage
from app.core.config import Settings, get_settings
from app.core.database import get_db
from app.core.deps import get_current_user
from app.schemas.folder import (
    FolderCreateRequest,
    FolderDeleteResponse,
    FolderListResponse,
    FolderOut,
    FolderUpdateRequest,
)
from app.services import folder_service
from app.services.image_storage import ImageStorageBackend

router = APIRouter(prefix="/folders", tags=["folders"])


@router.get("", response_model=FolderListResponse)
async def list_folders(
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncDatabase[dict[str, Any]] = Depends(get_db),
) -> FolderListResponse:
    return await folder_service.list_folders_with_stats(db, current_user["_id"])


@router.get("/{folder_id}", response_model=FolderOut)
async def get_folder(
    folder_id: str,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncDatabase[dict[str, Any]] = Depends(get_db),
) -> FolderOut:
    return await folder_service.get_folder_detail(db, current_user["_id"], folder_id)


@router.post("", response_model=FolderOut, status_code=status.HTTP_201_CREATED)
async def create_folder(
    payload: FolderCreateRequest,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncDatabase[dict[str, Any]] = Depends(get_db),
) -> FolderOut:
    return await folder_service.create_folder(db, current_user["_id"], payload)


@router.patch("/{folder_id}", response_model=FolderOut)
async def update_folder(
    folder_id: str,
    payload: FolderUpdateRequest,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncDatabase[dict[str, Any]] = Depends(get_db),
) -> FolderOut:
    return await folder_service.update_folder(db, current_user["_id"], folder_id, payload)


@router.delete("/{folder_id}", response_model=FolderDeleteResponse)
async def delete_folder(
    folder_id: str,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncDatabase[dict[str, Any]] = Depends(get_db),
    settings: Settings = Depends(get_settings),
    storage: ImageStorageBackend = Depends(get_image_storage),
) -> FolderDeleteResponse:
    return await folder_service.delete_folder_cascade(
        db,
        current_user["_id"],
        folder_id,
        storage=storage,
        settings=settings,
    )
