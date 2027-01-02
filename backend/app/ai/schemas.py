from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import Field, field_validator

from app.schemas.common import ApiSchema

SourceType = Literal["topic", "notes", "raw_text"]
BatchQuestionType = Literal["mcq", "qa", "mixed"]
DifficultyLevel = Literal["easy", "medium", "hard", "mixed"]
AssistMode = Literal[
    "explain_deeper",
    "eli5_analogy",
    "why_wrong",
    "mnemonic",
    "practical_example",
    "similar_practice",
    "custom",
]


class BatchGenerateRequest(ApiSchema):
    folder_id: str
    source_type: SourceType = "topic"
    source_content: str = Field(min_length=3, max_length=25000)
    count: int = Field(default=12, ge=0, le=20)
    question_type: BatchQuestionType = "mixed"
    difficulty: DifficultyLevel = "mixed"
    mcq_option_count: int = Field(default=4, ge=2, le=6)
    include_explanations: bool = True
    include_fill_in_blank: bool = True


# Permissive transport schema used as Gemini response_schema so our pure-Python
# DeterministicValidator tool can inspect and selectively repair malformed items
# instead of crashing on a single bad distractor.
class LlmMcqOption(ApiSchema):
    text: str
    is_correct: bool
    explanation: str | None = None


class LlmGeneratedQuestion(ApiSchema):
    type: Literal["mcq", "qa"]
    question_text: str | None = None
    options: list[LlmMcqOption] | None = None
    front: str | None = None
    back: str | None = None
    image_search_query: str | None = Field(default=None, max_length=120)
    image_placement: Literal["front", "back"] | None = None


class LlmBatchOutput(ApiSchema):
    questions: list[LlmGeneratedQuestion]


class DraftQuestionOut(ApiSchema):
    type: Literal["mcq", "qa"]
    question_text: str | None = None
    options: list[LlmMcqOption] | None = None
    front: str | None = None
    back: str | None = None
    image_attribution: str | None = None
    image_source_url: str | None = None


class BatchValidationIssue(ApiSchema):
    index: int
    reason: str
    question_preview: str = ""


class BatchGenerateResponse(ApiSchema):
    questions: list[DraftQuestionOut]
    requested_count: int
    valid_count: int
    dropped_count: int = 0
    model_used: str
    generation_ms: int
    repair_used: bool = False
    warnings: list[str] = Field(default_factory=list)
    folder_breadcrumb: str = ""


class PublicBatchGenerateResponse(ApiSchema):
    """End-user sanitized response omitting internal model names and latency metrics."""

    questions: list[DraftQuestionOut]
    requested_count: int
    valid_count: int
    dropped_count: int = 0
    warnings: list[str] = Field(default_factory=list)
    folder_breadcrumb: str = ""


AiJobStatus = Literal["queued", "running", "completed", "failed"]


class AiJobOut(ApiSchema):
    id: str
    folder_id: str
    folder_breadcrumb: str = ""
    status: AiJobStatus
    stage_message: str
    progress_step: int = 0
    total_steps: int = 4
    requested_count: int = 0
    valid_count: int = 0
    questions: list[DraftQuestionOut] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    error_message: str | None = None
    created_at: datetime
    updated_at: datetime
    completed_at: datetime | None = None


class AssistRequest(ApiSchema):
    mode: AssistMode
    selected_option_id: str | None = Field(default=None, max_length=64)
    user_prompt: str | None = Field(default=None, max_length=500)
    force_regenerate: bool = False

    @field_validator("user_prompt", mode="before")
    @classmethod
    def strip_prompt(cls, v: str | None) -> str | None:
        if v is None:
            return None
        s = v.strip()
        return s if s else None


class AiNoteOut(ApiSchema):
    id: str
    question_id: str
    mode: AssistMode
    selected_option_id: str | None = None
    user_prompt: str | None = None
    content: str
    model_used: str
    is_pinned: bool = False
    expires_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class PublicAiNoteOut(ApiSchema):
    """End-user AI note DTO omitting internal model identifiers."""

    id: str
    question_id: str
    mode: AssistMode
    selected_option_id: str | None = None
    user_prompt: str | None = None
    content: str
    is_pinned: bool = False
    expires_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class AiNoteListResponse(ApiSchema):
    notes: list[PublicAiNoteOut]


class PinToggleRequest(ApiSchema):
    is_pinned: bool


class PinToggleResponse(ApiSchema):
    note: PublicAiNoteOut
