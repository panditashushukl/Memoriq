from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import Field, field_validator

from app.schemas.common import ApiSchema

ImageSource = Literal["upload", "anki_import", "web_search"]
ImageStorageBackendName = Literal["local", "s3"]


class ImageOut(ApiSchema):
    id: str
    url: str
    markdown: str
    content_type: str
    ext: str
    size_bytes: int
    original_filename: str
    alt_text: str | None = None
    source: ImageSource
    source_url: str | None = None
    attribution: str | None = None
    created_at: datetime


class ImageSearchResult(ApiSchema):
    title: str
    image_url: str
    thumbnail_url: str
    content_type: str
    width: int | None = None
    height: int | None = None
    source_page_url: str | None = None
    attribution: str | None = None


class ImageSearchResponse(ApiSchema):
    query: str
    results: list[ImageSearchResult] = Field(default_factory=list)


class EmbedImageUrlRequest(ApiSchema):
    image_url: str = Field(min_length=8, max_length=2000)
    alt_text: str | None = Field(default=None, max_length=200)
    source_page_url: str | None = Field(default=None, max_length=2000)
    attribution: str | None = Field(default=None, max_length=300)

    @field_validator("image_url", "source_page_url", "attribution", "alt_text", mode="before")
    @classmethod
    def strip_strings(cls, v: str | None) -> str | None:
        if isinstance(v, str):
            stripped = v.strip()
            return stripped if stripped else None
        return v
