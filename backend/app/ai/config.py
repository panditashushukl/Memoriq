from __future__ import annotations

from dataclasses import dataclass

from app.core.config import Settings

VALID_THINKING_LEVELS = {"MINIMAL", "LOW", "MEDIUM", "HIGH", "XHIGH"}


@dataclass(frozen=True)
class AiConfig:
    api_key: str
    model_chain: tuple[str, ...]
    batch_thinking_level: str
    assist_thinking_level: str
    max_output_tokens_batch: int
    max_output_tokens_assist: int
    request_timeout_seconds: float
    rate_limit_rpm: int
    cache_ttl_days: int
    image_search_enabled: bool = True
    max_searched_images_per_batch: int = 5
    image_max_upload_bytes: int = 10 * 1024 * 1024

    @classmethod
    def from_settings(cls, settings: Settings) -> AiConfig:
        batch_level = settings.ai_batch_thinking_level.upper()
        if batch_level not in VALID_THINKING_LEVELS:
            batch_level = "MEDIUM"
        assist_level = settings.ai_assist_thinking_level.upper()
        if assist_level not in VALID_THINKING_LEVELS:
            assist_level = "LOW"
        return cls(
            api_key=settings.gemini_api_key,
            model_chain=tuple(settings.ai_model_chain),
            batch_thinking_level=batch_level,
            assist_thinking_level=assist_level,
            max_output_tokens_batch=settings.ai_max_output_tokens_batch,
            max_output_tokens_assist=settings.ai_max_output_tokens_assist,
            request_timeout_seconds=settings.ai_request_timeout_seconds,
            rate_limit_rpm=settings.ai_rate_limit_requests_per_minute,
            cache_ttl_days=settings.ai_cache_ttl_days,
            image_search_enabled=settings.image_search_enabled,
            max_searched_images_per_batch=max(0, min(20, int(settings.ai_max_searched_images_per_batch))),
            image_max_upload_bytes=settings.image_max_upload_bytes,
        )
