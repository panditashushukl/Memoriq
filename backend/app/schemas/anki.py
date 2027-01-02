from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import Field, field_validator, model_validator

from app.schemas.common import ApiSchema, FolderCountDelta
from app.schemas.question import McqOptionIn

AnkiCardSourceKind = Literal["basic", "cloze", "roundtrip_mcq"]


class AnkiPreviewFolder(ApiSchema):
    key: str = Field(min_length=1, max_length=128)
    name: str = Field(min_length=1, max_length=120)
    parent_key: str | None = Field(default=None, max_length=128)
    path_names: list[str] = Field(min_length=1)
    breadcrumb: str = Field(min_length=1)
    depth: int = Field(ge=0)
    direct_card_count: int = Field(default=0, ge=0)
    subtree_card_count: int = Field(default=0, ge=0)


class AnkiPreviewFolderNode(AnkiPreviewFolder):
    children: list[AnkiPreviewFolderNode] = Field(default_factory=list)


class AnkiPreviewCard(ApiSchema):
    key: str = Field(min_length=1, max_length=128)
    folder_key: str = Field(min_length=1, max_length=128)
    type: Literal["qa", "mcq"]
    front: str | None = Field(default=None, max_length=3000)
    back: str | None = Field(default=None, max_length=5000)
    question_text: str | None = Field(default=None, max_length=3000)
    options: list[McqOptionIn] | None = None
    source_kind: AnkiCardSourceKind = "basic"
    warnings: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_card_shape(self) -> AnkiPreviewCard:
        if self.type == "qa":
            if not self.front or not self.front.strip():
                raise ValueError("Q/A cards require non-empty front text.")
            if not self.back or not self.back.strip():
                raise ValueError("Q/A cards require non-empty back text.")
        else:
            if not self.question_text or not self.question_text.strip():
                raise ValueError("MCQ cards require non-empty question text.")
            if not self.options or len(self.options) < 2 or len(self.options) > 6:
                raise ValueError("MCQ cards must have between 2 and 6 options.")
            correct_count = sum(1 for opt in self.options if opt.is_correct)
            if correct_count != 1:
                raise ValueError(
                    f"MCQ cards must have strictly 1 correct option (got {correct_count})."
                )
        return self


class AnkiImportPreviewResponse(ApiSchema):
    preview_token: str
    expires_at: datetime
    source_filename: str
    root_folder_names: list[str]
    folders: list[AnkiPreviewFolder]
    tree: list[AnkiPreviewFolderNode]
    cards: list[AnkiPreviewCard]
    total_folders: int
    total_cards: int
    qa_count: int
    mcq_count: int
    skipped_cards_count: int = 0
    skipped_media_count: int = 0
    imported_media_count: int = 0
    warnings: list[str] = Field(default_factory=list)


class AnkiImportCommitRequest(ApiSchema):
    preview_token: str | None = Field(default=None, max_length=128)
    parent_folder_id: str | None = None
    root_rename: str | None = Field(default=None, max_length=120)
    merge_existing: bool = True
    excluded_folder_keys: list[str] = Field(default_factory=list)
    excluded_card_keys: list[str] = Field(default_factory=list)
    folders: list[AnkiPreviewFolder] | None = None
    cards: list[AnkiPreviewCard] | None = None

    @field_validator("root_rename", "parent_folder_id", "preview_token", mode="before")
    @classmethod
    def empty_to_none(cls, v: str | None) -> str | None:
        if isinstance(v, str):
            stripped = v.strip()
            return stripped if stripped else None
        return v

    @model_validator(mode="after")
    def require_source(self) -> AnkiImportCommitRequest:
        has_token = bool(self.preview_token)
        has_direct = self.folders is not None and self.cards is not None
        if not has_token and not has_direct:
            raise ValueError("Provide a preview_token or confirmed folders and cards.")
        return self


class AnkiImportCommitResponse(ApiSchema):
    created_folders_count: int
    merged_folders_count: int
    imported_questions_count: int
    skipped_questions_count: int
    root_folder_ids: list[str]
    primary_folder_id: str | None = None
    primary_folder_name: str | None = None
    folder_deltas: list[FolderCountDelta] = Field(default_factory=list)
    notification_created: bool = False
