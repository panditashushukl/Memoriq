from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import Field

from app.schemas.common import ApiSchema, FolderCountDelta, SrsRating
from app.schemas.question import QuestionOut, SrsStateOut

SessionScope = Literal["folder", "random_folder", "all"]
QueueStatus = Literal["pending", "requeued", "done"]
SessionStatus = Literal["active", "completed", "abandoned"]


class ScheduleOptionOut(ApiSchema):
    seconds: int
    label: str


class ScheduleOptionsOut(ApiSchema):
    again: ScheduleOptionOut
    hard: ScheduleOptionOut
    medium: ScheduleOptionOut
    easy: ScheduleOptionOut


class SessionCreateRequest(ApiSchema):
    scope: SessionScope = "all"
    target_folder_id: str | None = None
    include_subfolders: bool = True
    resume_existing: bool = True
    batch_size: int = Field(default=20, ge=1, le=50)


class QueueItemOut(ApiSchema):
    question_id: str
    scheduled_for: datetime
    status: QueueStatus
    attempts: int = 0
    last_rating: SrsRating | None = None
    schedule_options: ScheduleOptionsOut | None = None


class SessionOut(ApiSchema):
    id: str
    scope: SessionScope
    target_folder_id: str | None = None
    target_folder_name: str | None = None
    include_subfolders: bool
    queue: list[QueueItemOut]
    cursor: int = 0
    completed_count: int
    total_initial_count: int
    remaining_count: int
    due_now_in_session: int
    status: SessionStatus
    created_at: datetime
    updated_at: datetime


class SessionHydratedResponse(ApiSchema):
    session: SessionOut
    questions: list[QuestionOut]
    schedule_options_by_question: dict[str, ScheduleOptionsOut] = Field(default_factory=dict)
    has_more: bool


class ReviewRequest(ApiSchema):
    question_id: str
    rating: SrsRating
    client_event_id: str = Field(min_length=4, max_length=128)
    revealed: bool = True


class ReviewResponse(ApiSchema):
    idempotent_replay: bool = False
    question_id: str
    rating: SrsRating
    srs: SrsStateOut
    interval_seconds: int
    interval_label: str
    requeued: bool
    requeue_at: datetime | None = None
    next_schedule_options: ScheduleOptionsOut | None = None
    session: SessionOut
    folder_deltas: list[FolderCountDelta] = Field(default_factory=list)


class SessionCompleteRequest(ApiSchema):
    status: Literal["completed", "abandoned"] = "completed"
