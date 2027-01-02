from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import Field, model_validator

from app.core.password_policy import MAX_PASSWORD_LENGTH, validate_password_strength
from app.schemas.auth import StrictAuthSchema, UserRole
from app.schemas.common import ApiSchema
from app.schemas.folder import FolderOut, FolderTreeNode
from app.schemas.question import QuestionOut


class AdminOverviewOut(ApiSchema):
    total_users: int
    active_users: int
    total_folders: int
    total_questions: int
    mcq_count: int
    qa_count: int
    total_reviews: int


class AdminUserSummary(ApiSchema):
    id: str
    name: str
    email: str
    role: UserRole
    is_active: bool
    created_at: datetime
    folder_count: int = 0
    question_count: int = 0
    practiced_count: int = 0
    last_active_at: datetime | None = None


class AdminUserListResponse(ApiSchema):
    items: list[AdminUserSummary]
    total: int
    page: int
    limit: int
    total_pages: int


class AdminUserFoldersResponse(ApiSchema):
    user: AdminUserSummary
    folders: list[FolderOut]
    tree: list[FolderTreeNode]


class AdminQuestionItem(QuestionOut):
    owner_id: str
    owner_name: str
    owner_email: str


class AdminQuestionListResponse(ApiSchema):
    items: list[AdminQuestionItem]
    total: int
    page: int
    limit: int
    total_pages: int
    folder_name: str | None = None
    folder_breadcrumb: str | None = None


class AdminAuditEntry(ApiSchema):
    id: str
    admin_id: str
    action: str
    target_user_id: str | None = None
    request_id: str | None = None
    ip_address: str | None = None
    timestamp: datetime
    metadata: dict[str, str | int | None] = Field(default_factory=dict)


class AdminResetPasswordRequest(StrictAuthSchema):
    new_password: str = Field(min_length=1, max_length=MAX_PASSWORD_LENGTH)
    confirm_new_password: str = Field(min_length=1, max_length=MAX_PASSWORD_LENGTH)

    @model_validator(mode="after")
    def verify_password_match(self) -> AdminResetPasswordRequest:
        if self.new_password != self.confirm_new_password:
            raise ValueError("Passwords do not match.")
        violations = validate_password_strength(self.new_password)
        if violations:
            raise ValueError(violations[0])
        return self


AdminQuestionTypeFilter = Literal["mcq", "qa"]
