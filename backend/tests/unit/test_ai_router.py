from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from google.genai import errors as genai_errors

from app.ai.config import AiConfig
from app.ai.rate_limiter import AsyncTokenBucketLimiter
from app.ai.router import FreeTierModelRouter
from app.ai.schemas import LlmBatchOutput
from app.core.errors import AppError, QuotaExhaustedError, RateLimitError


def _make_api_error(code: int, message: str) -> genai_errors.APIError:
    err = genai_errors.APIError(code, {"error": {"code": code, "message": message, "status": "RESOURCE_EXHAUSTED" if code == 429 else "INTERNAL"}})
    return err


class _FakeModelsAsync:
    def __init__(self, handlers):
        self.handlers = handlers
        self.called_models: list[str] = []

    async def generate_content(self, *, model, contents, config):
        self.called_models.append(model)
        handler = self.handlers.pop(0)
        if isinstance(handler, Exception):
            raise handler
        return SimpleNamespace(text=handler)

    async def generate_content_stream(self, *, model, contents, config):
        self.called_models.append(model)
        handler = self.handlers.pop(0)
        if isinstance(handler, Exception):
            raise handler

        async def _gen():
            for chunk in handler:
                if isinstance(chunk, Exception):
                    raise chunk
                yield SimpleNamespace(text=chunk)

        return _gen()


class _FakeGenAiClient:
    def __init__(self, handlers):
        self.models_async = _FakeModelsAsync(handlers)
        self.aio = SimpleNamespace(models=self.models_async)


def _config() -> AiConfig:
    return AiConfig(
        api_key="test-key",
        model_chain=("gemini-helium", "gemini-4-hydrogen", "gemini-3.8-flash", "gemini-3.5-flash-lite"),
        batch_thinking_level="MEDIUM",
        assist_thinking_level="LOW",
        max_output_tokens_batch=4096,
        max_output_tokens_assist=512,
        request_timeout_seconds=10.0,
        rate_limit_rpm=2,
        cache_ttl_days=30,
    )


@pytest.mark.asyncio
async def test_router_cascades_across_all_models_on_429() -> None:
    payload = json.dumps({"questions": [{"type": "qa", "front": "Q?", "back": "A"}]})
    client = _FakeGenAiClient(
        [
            _make_api_error(429, "Quota exceeded on helium"),
            _make_api_error(429, "Quota exceeded on hydrogen"),
            _make_api_error(429, "Quota exceeded on 3.8 flash"),
            payload,
        ]
    )
    router = FreeTierModelRouter(_config(), client=client)  # type: ignore[arg-type]
    parsed, model_used = await router.generate_structured(
        system_instruction="sys",
        prompt="hi",
        response_model=LlmBatchOutput,
    )
    assert model_used == "gemini-3.5-flash-lite"
    assert len(parsed.questions) == 1
    assert client.models_async.called_models == [
        "gemini-helium",
        "gemini-4-hydrogen",
        "gemini-3.8-flash",
        "gemini-3.5-flash-lite",
    ]


@pytest.mark.asyncio
async def test_router_raises_quota_exhausted_when_all_models_429() -> None:
    client = _FakeGenAiClient([_make_api_error(429, "limit") for _ in range(4)])
    router = FreeTierModelRouter(_config(), client=client)  # type: ignore[arg-type]
    with pytest.raises(QuotaExhaustedError) as exc_info:
        await router.generate_structured(
            system_instruction="sys",
            prompt="hi",
            response_model=LlmBatchOutput,
        )
    assert exc_info.value.code == "429_QUOTA_EXHAUSTED"


@pytest.mark.asyncio
async def test_router_retries_5xx_once_then_cascades(monkeypatch) -> None:
    async def no_sleep(_s):
        return None

    monkeypatch.setattr("app.ai.router.asyncio.sleep", no_sleep)
    payload = json.dumps({"questions": [{"type": "qa", "front": "Q", "back": "A"}]})
    client = _FakeGenAiClient(
        [
            _make_api_error(503, "temporary 1"),
            _make_api_error(503, "temporary 2"),
            payload,
        ]
    )
    router = FreeTierModelRouter(_config(), client=client)  # type: ignore[arg-type]
    _, model_used = await router.generate_structured(
        system_instruction="sys",
        prompt="hi",
        response_model=LlmBatchOutput,
    )
    assert model_used == "gemini-4-hydrogen"
    assert client.models_async.called_models == [
        "gemini-helium",
        "gemini-helium",
        "gemini-4-hydrogen",
    ]


@pytest.mark.asyncio
async def test_router_stream_cascades_on_429_and_errors_mid_stream() -> None:
    client = _FakeGenAiClient(
        [
            _make_api_error(429, "rate limit"),
            ["Hello ", "world!"],
        ]
    )
    router = FreeTierModelRouter(_config(), client=client)  # type: ignore[arg-type]
    chunks = [pair async for pair in router.stream_text(system_instruction="s", prompt="p")]
    assert "".join(c for c, _ in chunks) == "Hello world!"
    assert chunks[0][1] == "gemini-4-hydrogen"

    mid_fail_client = _FakeGenAiClient([["partial ", _make_api_error(500, "boom")]])
    mid_router = FreeTierModelRouter(_config(), client=mid_fail_client)  # type: ignore[arg-type]
    with pytest.raises(AppError, match="interrupted"):
        _ = [pair async for pair in mid_router.stream_text(system_instruction="s", prompt="p")]


@pytest.mark.asyncio
async def test_token_bucket_rate_limiter() -> None:
    limiter = AsyncTokenBucketLimiter(requests_per_minute=2)
    await limiter.acquire("u1")
    await limiter.acquire("u1")
    with pytest.raises(RateLimitError) as exc_info:
        await limiter.acquire("u1")
    assert exc_info.value.code == "429_RATE_LIMITED"
    # Different user has independent bucket
    await limiter.acquire("u2")


@pytest.mark.asyncio
async def test_router_retries_and_cascades_on_httpx2_remote_protocol_error(monkeypatch) -> None:
    import httpx2

    async def no_sleep(_s):
        return None

    monkeypatch.setattr("app.ai.router.asyncio.sleep", no_sleep)
    payload = json.dumps({"questions": [{"type": "qa", "front": "Q?", "back": "A"}]})

    # Persistent disconnect on first model retries once, then cascades to next model
    client = _FakeGenAiClient(
        [
            httpx2.RemoteProtocolError("Server disconnected without sending a response."),
            httpx2.RemoteProtocolError("Server disconnected without sending a response."),
            payload,
        ]
    )
    router = FreeTierModelRouter(_config(), client=client)  # type: ignore[arg-type]
    parsed, model_used = await router.generate_structured(
        system_instruction="sys",
        prompt="hi",
        response_model=LlmBatchOutput,
    )
    assert len(parsed.questions) == 1
    assert model_used == "gemini-4-hydrogen"
    assert client.models_async.called_models == [
        "gemini-helium",
        "gemini-helium",
        "gemini-4-hydrogen",
    ]

    # Single transient disconnect during stream retries and succeeds on same model
    stream_client = _FakeGenAiClient(
        [
            httpx2.RemoteProtocolError("Server disconnected without sending a response."),
            ["Recovered ", "stream!"],
        ]
    )
    stream_router = FreeTierModelRouter(_config(), client=stream_client)  # type: ignore[arg-type]
    chunks = [pair async for pair in stream_router.stream_text(system_instruction="s", prompt="p")]
    assert "".join(c for c, _ in chunks) == "Recovered stream!"
    assert chunks[0][1] == "gemini-helium"
    assert stream_client.models_async.called_models == ["gemini-helium", "gemini-helium"]
