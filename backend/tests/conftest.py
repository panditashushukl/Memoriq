from __future__ import annotations

from collections.abc import AsyncIterator, Sequence
from typing import Any, TypeVar
from uuid import uuid4

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from langchain_core.tools import BaseTool
from pydantic import BaseModel

from app.ai.config import AiConfig
from app.ai.rate_limiter import AsyncTokenBucketLimiter
from app.ai.router import ModelToolCall, ToolStepResult
from app.ai.service import AiService
from app.core.config import Settings
from app.core.database import db_manager
from app.core.rate_limit import auth_rate_limiter
from app.db.migrate import run_migrations_up
from app.main import create_app

T = TypeVar("T", bound=BaseModel)


class FakeModelRouter:
    """Deterministic test double implementing ModelRouterProtocol."""

    def __init__(
        self,
        structured_responses: list[BaseModel | Exception] | None = None,
        stream_chunks: list[str] | None = None,
        tool_responses: list[ToolStepResult] | None = None,
        model_name: str = "gemini-helium",
    ) -> None:
        self.structured_responses = list(structured_responses or [])
        self.stream_chunks = list(stream_chunks or ["This ", "is ", "a streamed explanation."])
        self.tool_responses = list(tool_responses or [])
        self.model_name = model_name
        self.structured_calls: list[dict[str, Any]] = []
        self.stream_calls: list[dict[str, Any]] = []
        self.tool_calls_made: list[dict[str, Any]] = []

    async def generate_structured(
        self,
        *,
        system_instruction: str,
        prompt: str,
        response_model: type[T],
        thinking_level: str | None = None,
        max_output_tokens: int | None = None,
    ) -> tuple[T, str]:
        self.structured_calls.append(
            {
                "system_instruction": system_instruction,
                "prompt": prompt,
                "response_model": response_model,
                "thinking_level": thinking_level,
            }
        )
        if not self.structured_responses:
            raise AssertionError("FakeModelRouter ran out of structured_responses")
        item = self.structured_responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item, self.model_name  # type: ignore[return-value]

    async def generate_with_tools(
        self,
        *,
        system_instruction: str,
        contents: list[dict[str, Any]],
        tools: Sequence[BaseTool],
        thinking_level: str | None = None,
        max_output_tokens: int | None = None,
    ) -> ToolStepResult:
        self.tool_calls_made.append(
            {
                "system_instruction": system_instruction,
                "contents": contents,
                "tool_names": [t.name for t in tools],
            }
        )
        if self.tool_responses:
            return self.tool_responses.pop(0)
        return ToolStepResult(
            text="",
            tool_calls=[
                ModelToolCall(
                    id="call_test_1",
                    name=tools[0].name,
                    args={"folder_id": "0" * 24, "exclude_question_id": "0" * 24, "limit": 3},
                )
            ],
            model_used=self.model_name,
        )

    async def stream_text(
        self,
        *,
        system_instruction: str,
        prompt: str,
        thinking_level: str | None = None,
        max_output_tokens: int | None = None,
    ) -> AsyncIterator[tuple[str, str]]:
        self.stream_calls.append(
            {
                "system_instruction": system_instruction,
                "prompt": prompt,
                "thinking_level": thinking_level,
            }
        )
        for chunk in self.stream_chunks:
            yield chunk, self.model_name


@pytest.fixture(scope="session")
def test_settings(tmp_path_factory: pytest.TempPathFactory) -> Settings:
    img_dir = tmp_path_factory.mktemp("memoriq_test_images")
    return Settings(
        environment="development",
        mongodb_uri="mongodb://localhost:27017",
        mongodb_db_name=f"memoriq_test_{uuid4().hex[:8]}",
        jwt_secret_key="test-jwt-secret-key-at-least-32-bytes-long",
        access_token_expire_minutes=15,
        refresh_token_expire_days=7,
        cookie_secure=False,
        password_pepper="test-pepper-secret-value-for-argon2id",
        auth_rate_limit_per_minute=30,
        login_max_failed_attempts=5,
        login_lockout_minutes=15,
        admin_email="boss@memoriq.app",
        admin_password="Cobalt!Orbit#9847Safe",
        log_format="console",
        gemini_api_key="test-key",
        ai_rate_limit_requests_per_minute=60,
        image_storage_backend="local",
        local_image_storage_dir=str(img_dir),
    )


@pytest_asyncio.fixture(scope="session")
async def test_db(test_settings: Settings):
    db = await db_manager.connect(test_settings)
    await run_migrations_up(db)
    yield db
    assert db_manager.client is not None
    await db_manager.client.drop_database(test_settings.mongodb_db_name)
    await db_manager.close()


@pytest_asyncio.fixture(autouse=True)
async def clean_collections(test_db):
    await auth_rate_limiter.reset()
    yield
    await auth_rate_limiter.reset()
    for col in (
        "users",
        "refresh_tokens",
        "password_reset_tokens",
        "folders",
        "questions",
        "revision_sessions",
        "review_events",
        "question_ai_responses",
        "notifications",
        "ai_jobs",
        "admin_audit_logs",
        "anki_import_previews",
        "images",
    ):
        await test_db[col].delete_many({})


class FakeEmailSender:
    """In-memory email sender capturing reset links during tests without SMTP."""

    def __init__(self) -> None:
        self.sent: list[dict[str, Any]] = []

    async def send_password_reset_email(
        self,
        *,
        to_email: str,
        recipient_name: str,
        reset_url: str,
        expires_minutes: int,
    ) -> bool:
        self.sent.append(
            {
                "to_email": to_email,
                "recipient_name": recipient_name,
                "reset_url": reset_url,
                "expires_minutes": expires_minutes,
            }
        )
        return True


@pytest.fixture
def fake_router() -> FakeModelRouter:
    return FakeModelRouter()


@pytest.fixture
def fake_mailer() -> FakeEmailSender:
    return FakeEmailSender()


@pytest_asyncio.fixture
async def api_client(
    test_settings: Settings,
    test_db,
    fake_router: FakeModelRouter,
    fake_mailer: FakeEmailSender,
):
    ai_service = AiService(
        config=AiConfig.from_settings(test_settings),
        router=fake_router,
        rate_limiter=AsyncTokenBucketLimiter(60),
    )
    app = create_app(
        settings=test_settings,
        ai_service=ai_service,
        email_sender=fake_mailer,
    )
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        yield client
