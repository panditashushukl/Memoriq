from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from pymongo.asynchronous.database import AsyncDatabase

from app.core.database import get_db
from app.core.deps import get_current_user
from app.schemas.dashboard import DashboardOut
from app.services import dashboard_service

router = APIRouter(prefix="/dashboard", tags=["dashboard"])


@router.get("", response_model=DashboardOut)
async def get_dashboard(
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncDatabase[dict[str, Any]] = Depends(get_db),
) -> DashboardOut:
    return await dashboard_service.get_dashboard(db, current_user["_id"])
