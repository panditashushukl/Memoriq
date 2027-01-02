from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal
from uuid import uuid4

from pydantic import Field, ValidationError, field_validator, model_validator

from app.schemas.common import ApiSchema, FolderCountDelta, SrsRating


def _normalize_optional_text(value: str | None) -> str | None:
    if value is None:
        return None
    stripped = value.strip()
    return stripped if stripped else None


class McqOptionIn(ApiSchema):
    id: str | None = Field(default=None, max_length=64)
    text: str = Field(min_length=1, max_length=1000)
    is_correct: bool
    explanation: str | None = Field(default=None, max_length=2000)

    @field_validator("explanation", mode="before")
    @classmethod
    def clean_explanation(cls, v: str | None) -> str | None:
        return _normalize_optional_text(v)

    @model_validator(mode="after")
    def ensure_id(self) -> McqOptionIn:
        if not self.id or not self.id.strip():
            self.id = f"opt_{uuid4().hex[:8]}"
        return self


class McqOptionOut(ApiSchema):
    id: str
    text: str
    is_correct: bool
    explanation: str | None = None


class SrsStateOut(ApiSchema):
    next_due_at: datetime
    last_rating: SrsRating | None = None
    times_practiced: int = 0
    last_practiced_at: datetime | None = None
    last_interval_seconds: int | None = None
    is_practiced: bool = False


class McqQuestionPayload(ApiSchema):
    type: Literal["mcq"] = "mcq"
    question_text: str = Field(min_length=1, max_length=3000)
    options: list[McqOptionIn]

    @model_validator(mode="after")
    def validate_options(self) -> McqQuestionPayload:
        if len(self.options) < 2 or len(self.options) > 6:
            raise ValueError("MCQ questions must have between 2 and 6 options.")
        correct_count = sum(1 for opt in self.options if opt.is_correct)
        if correct_count != 1:
            raise ValueError(
                f"MCQ questions must have strictly 1 correct option (got {correct_count})."
            )
        seen_ids: set[str] = set()
        for opt in self.options:
            assert opt.id is not None
            if opt.id in seen_ids:
                opt.id = f"opt_{uuid4().hex[:8]}"
            seen_ids.add(opt.id)
        return self


class QaQuestionPayload(ApiSchema):
    type: Literal["qa"] = "qa"
    front: str = Field(min_length=1, max_length=3000)
    back: str = Field(min_length=1, max_length=5000)


QuestionPayload = Annotated[
    McqQuestionPayload | QaQuestionPayload,
    Field(discriminator="type"),
]


class McqQuestionCreateRequest(McqQuestionPayload):
    folder_id: str


class QaQuestionCreateRequest(QaQuestionPayload):
    folder_id: str


QuestionCreateRequest = Annotated[
    McqQuestionCreateRequest | QaQuestionCreateRequest,
    Field(discriminator="type"),
]


class QuestionUpdateRequest(ApiSchema):
    folder_id: str | None = None
    question_text: str | None = Field(default=None, min_length=1, max_length=3000)
    options: list[McqOptionIn] | None = None
    front: str | None = Field(default=None, min_length=1, max_length=3000)
    back: str | None = Field(default=None, min_length=1, max_length=5000)

    @model_validator(mode="after")
    def validate_partial_options(self) -> QuestionUpdateRequest:
        if self.options is not None:
            if len(self.options) < 2 or len(self.options) > 6:
                raise ValueError("MCQ questions must have between 2 and 6 options.")
            correct_count = sum(1 for opt in self.options if opt.is_correct)
            if correct_count != 1:
                raise ValueError(
                    f"MCQ questions must have strictly 1 correct option (got {correct_count})."
                )
        return self


class QuestionOut(ApiSchema):
    id: str
    folder_id: str
    folder_name: str | None = None
    folder_breadcrumb: str | None = None
    type: Literal["mcq", "qa"]
    question_text: str | None = None
    options: list[McqOptionOut] | None = None
    front: str | None = None
    back: str | None = None
    image_ids: list[str] = Field(default_factory=list)
    srs: SrsStateOut
    created_at: datetime
    updated_at: datetime


class QuestionMutationResponse(ApiSchema):
    question: QuestionOut
    folder_deltas: list[FolderCountDelta] = Field(default_factory=list)


class QuestionDeleteResponse(ApiSchema):
    deleted_id: str
    folder_deltas: list[FolderCountDelta] = Field(default_factory=list)


class ItemValidationError(ApiSchema):
    index: int
    field: str
    message: str


class BulkCreateRequest(ApiSchema):
    folder_id: str
    questions: list[dict[str, object]] = Field(min_length=1, max_length=200)


class ValidateJsonRequest(ApiSchema):
    questions: list[dict[str, object]] = Field(min_length=1, max_length=200)


class ValidateJsonResponse(ApiSchema):
    valid: bool
    valid_count: int
    error_count: int
    errors: list[ItemValidationError] = Field(default_factory=list)


class BulkCreateResponse(ApiSchema):
    inserted_count: int
    questions: list[QuestionOut]
    folder_deltas: list[FolderCountDelta] = Field(default_factory=list)


class BulkMoveQuestionsRequest(ApiSchema):
    question_ids: list[str] = Field(min_length=1, max_length=200)
    target_folder_id: str


class BulkMoveQuestionsResponse(ApiSchema):
    moved_count: int
    skipped_count: int = 0
    target_folder_id: str
    folder_deltas: list[FolderCountDelta] = Field(default_factory=list)


class QuestionListResponse(ApiSchema):
    items: list[QuestionOut]
    total: int
    page: int
    page_size: int
    total_pages: int


def validate_question_items(
    raw_items: list[dict[str, object]],
) -> tuple[list[McqQuestionPayload | QaQuestionPayload], list[ItemValidationError]]:
    """Validate raw question dicts item-by-item and return crisp error locations."""
    valid_items: list[McqQuestionPayload | QaQuestionPayload] = []
    errors: list[ItemValidationError] = []

    for idx, raw in enumerate(raw_items):
        if not isinstance(raw, dict):
            errors.append(
                ItemValidationError(
                    index=idx,
                    field="$",
                    message="Each entry must be a JSON object.",
                )
            )
            continue

        q_type = raw.get("type")
        if q_type not in ("mcq", "qa"):
            errors.append(
                ItemValidationError(
                    index=idx,
                    field="type",
                    message=f"Expected 'mcq' or 'qa', got {q_type!r}.",
                )
            )
            continue

        try:
            if q_type == "mcq":
                valid_items.append(McqQuestionPayload.model_validate(raw))
            else:
                valid_items.append(QaQuestionPayload.model_validate(raw))
        except ValidationError as exc:
            for err in exc.errors():
                loc = ".".join(str(p) for p in err.get("loc", [])) or "$"
                errors.append(
                    ItemValidationError(
                        index=idx,
                        field=loc,
                        message=err.get("msg", "Invalid value"),
                    )
                )

    return valid_items, errors
