from __future__ import annotations

from pydantic import Field

from app.schemas.common import ApiSchema
from app.schemas.folder import FolderOut
from app.schemas.question import QuestionOut
from app.schemas.session import SessionOut


class RatingBreakdown(ApiSchema):
    again: int = 0
    hard: int = 0
    medium: int = 0
    easy: int = 0
    unrated: int = 0


class DashboardOut(ApiSchema):
    total_questions: int
    due_now: int
    practiced_count: int
    reviewed_today: int
    folder_count: int
    rating_breakdown: RatingBreakdown
    active_session: SessionOut | None = None
    due_preview: list[QuestionOut] = Field(default_factory=list)
    root_folders: list[FolderOut] = Field(default_factory=list)
