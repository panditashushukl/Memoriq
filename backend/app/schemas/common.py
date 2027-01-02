from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict

SrsRating = Literal["again", "hard", "medium", "easy"]
QuestionType = Literal["mcq", "qa"]
ThemePreference = Literal["light", "dark", "system"]


class ApiSchema(BaseModel):
    model_config = ConfigDict(populate_by_name=True, str_strip_whitespace=True)


class MessageResponse(ApiSchema):
    message: str


class FolderCountDelta(ApiSchema):
    folder_id: str
    total_delta: int = 0
    due_delta: int = 0
    practiced_delta: int = 0
