from __future__ import annotations

from fastapi import APIRouter

from app.api.v1 import (
    admin,
    ai,
    anki,
    auth,
    dashboard,
    folders,
    health,
    images,
    notifications,
    questions,
    sessions,
    users,
)

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(health.router)
api_router.include_router(auth.router)
api_router.include_router(users.router)
api_router.include_router(folders.router)
api_router.include_router(questions.router)
api_router.include_router(images.router)
api_router.include_router(anki.router)
api_router.include_router(dashboard.router)
api_router.include_router(sessions.router)
api_router.include_router(ai.router)
api_router.include_router(notifications.router)
api_router.include_router(admin.router)
