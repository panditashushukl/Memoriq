from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_ROOT_ENV = Path(__file__).resolve().parents[3] / ".env"
_LOCAL_ENV = Path(__file__).resolve().parents[2] / ".env"

ALLOWED_JWT_ALGORITHMS = frozenset({"HS256", "HS384", "HS512"})


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=[str(_ROOT_ENV), str(_LOCAL_ENV)],
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = "Memoriq API"
    app_version: str = "1.1.0"
    environment: str = "development"

    mongodb_uri: str = "mongodb://localhost:27017"
    mongodb_db_name: str = "memoriq"

    jwt_secret_key: str = "dev-insecure-secret-change-in-production-32bytes"
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 15
    refresh_token_expire_days: int = 14
    cookie_secure: bool | None = None
    access_cookie_name: str = "memoriq_access_token"
    refresh_cookie_name: str = "memoriq_refresh_token"
    password_pepper: str = ""

    # Brute-force & rate limiting
    auth_rate_limit_per_minute: int = 15
    login_max_failed_attempts: int = 5
    login_lockout_minutes: int = 15

    # Env-configured admin bootstrap
    admin_email: str = ""
    admin_password: str = ""

    # Password reset links & Gmail SMTP (Python smtplib)
    frontend_url: str = "http://localhost:5173"
    reset_token_expire_minutes: int = 30
    smtp_host: str = "smtp.gmail.com"
    smtp_port: int = 465
    smtp_use_ssl: bool | None = None
    smtp_username: str = ""
    smtp_app_password: str = ""
    smtp_from_email: str = ""
    smtp_from_name: str = "Memoriq"

    # CORS (explicit allowlist; '*' is rejected when credentials are enabled)
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173,http://localhost:4173,http://127.0.0.1:4173"

    # Structured logging
    log_format: Literal["console", "json"] = "console"
    log_level: str = "INFO"
    log_dir: str = "logs"

    # AI / Gemini Free Tier
    gemini_api_key: str = ""
    ai_primary_model: str = "gemini-helium"
    ai_fallback_models: str = "gemini-4-hydrogen,gemini-3.8-flash,gemini-3.5-flash-lite"
    ai_batch_thinking_level: str = "MEDIUM"
    ai_assist_thinking_level: str = "LOW"
    ai_max_output_tokens_batch: int = 8192
    ai_max_output_tokens_assist: int = 1024
    ai_request_timeout_seconds: float = 45.0
    ai_rate_limit_requests_per_minute: int = 12
    ai_cache_ttl_days: int = 30

    # Anki (.apkg) import/export guardrails
    anki_max_upload_mb: int = 25
    anki_max_uncompressed_mb: int = 100
    anki_preview_ttl_minutes: int = 30
    anki_max_cards_per_import: int = 5000

    # Image storage (local filesystem for dev, S3 bucket for server)
    image_storage_backend: Literal["local", "s3"] = "local"
    local_image_storage_dir: str = "uploads/images"
    image_max_upload_mb: int = 10
    image_max_per_card: int = 10
    s3_bucket_name: str = ""
    s3_region: str = "us-east-1"
    s3_prefix: str = "memoriq/images"
    s3_endpoint_url: str = ""
    s3_access_key_id: str = ""
    s3_secret_access_key: str = ""
    s3_serve_mode: Literal["proxy", "presigned"] = "proxy"
    s3_presigned_url_ttl_seconds: int = 300

    # Image search (search existing images only; image generation is disabled)
    image_search_enabled: bool = True
    image_search_timeout_seconds: float = 10.0
    image_search_user_agent: str = "Memoriq/1.1 (spaced-repetition study app)"
    ai_max_searched_images_per_batch: int = 5

    @field_validator("jwt_algorithm")
    @classmethod
    def validate_jwt_algorithm(cls, v: str) -> str:
        alg = v.strip().upper()
        if alg not in ALLOWED_JWT_ALGORITHMS:
            raise ValueError(
                f"JWT_ALGORITHM must be one of {sorted(ALLOWED_JWT_ALGORITHMS)}, got {v!r}"
            )
        return alg

    @field_validator("log_format", mode="before")
    @classmethod
    def normalize_log_format(cls, v: str) -> str:
        if isinstance(v, str):
            lowered = v.strip().lower()
            if lowered in ("console", "json"):
                return lowered
        return "console"

    @field_validator("image_storage_backend", mode="before")
    @classmethod
    def normalize_image_storage_backend(cls, v: str) -> str:
        if isinstance(v, str):
            lowered = v.strip().lower()
            if lowered in ("local", "s3"):
                return lowered
        raise ValueError("IMAGE_STORAGE_BACKEND must be 'local' or 's3'.")

    @field_validator("s3_serve_mode", mode="before")
    @classmethod
    def normalize_s3_serve_mode(cls, v: str) -> str:
        if isinstance(v, str):
            lowered = v.strip().lower()
            if lowered in ("proxy", "presigned"):
                return lowered
        return "proxy"

    @property
    def is_production(self) -> bool:
        return self.environment.strip().lower() == "production"

    @property
    def effective_cookie_secure(self) -> bool:
        if self.cookie_secure is not None:
            return self.cookie_secure
        return self.is_production

    @property
    def cors_origin_list(self) -> list[str]:
        origins = [o.strip() for o in self.cors_origins.split(",") if o.strip()]
        # Never allow wildcard origin when credentials are enabled
        return [o for o in origins if o != "*"]

    @property
    def effective_smtp_use_ssl(self) -> bool:
        if self.smtp_use_ssl is not None:
            return self.smtp_use_ssl
        return self.smtp_port == 465

    @property
    def smtp_configured(self) -> bool:
        user = self.smtp_username.strip()
        pw = self.smtp_app_password.replace(" ", "").strip()
        if not self.smtp_host.strip() or not user or not pw:
            return False
        placeholders = {
            "your-gmail-address@gmail.com",
            "your-16-char-app-password",
            "placeholder",
            "changeme",
        }
        return user.lower() not in placeholders and pw.lower() not in placeholders

    @property
    def effective_smtp_from_email(self) -> str:
        return self.smtp_from_email.strip() or self.smtp_username.strip()

    @property
    def effective_frontend_url(self) -> str:
        return self.frontend_url.strip().rstrip("/")

    @property
    def ai_enabled(self) -> bool:
        key = self.gemini_api_key.strip()
        if not key:
            return False
        return key.lower() not in {
            "your_gemini_api_key_here",
            "placeholder",
            "changeme",
            "none",
        }

    @property
    def ai_model_chain(self) -> list[str]:
        fallbacks = [m.strip() for m in self.ai_fallback_models.split(",") if m.strip()]
        seen: set[str] = set()
        chain: list[str] = []
        for model in [self.ai_primary_model.strip(), *fallbacks]:
            if model and model not in seen:
                seen.add(model)
                chain.append(model)
        return chain

    @property
    def anki_max_upload_bytes(self) -> int:
        return max(1, int(self.anki_max_upload_mb)) * 1024 * 1024

    @property
    def anki_max_uncompressed_bytes(self) -> int:
        return max(1, int(self.anki_max_uncompressed_mb)) * 1024 * 1024

    @property
    def image_max_upload_bytes(self) -> int:
        return max(1, int(self.image_max_upload_mb)) * 1024 * 1024

    @property
    def resolved_local_image_dir(self) -> Path:
        raw = Path(self.local_image_storage_dir.strip() or "uploads/images")
        if raw.is_absolute():
            return raw.resolve()
        return (Path(__file__).resolve().parents[2] / raw).resolve()

    @property
    def s3_configured(self) -> bool:
        return bool(self.s3_bucket_name.strip())


@lru_cache
def get_settings() -> Settings:
    return Settings()
