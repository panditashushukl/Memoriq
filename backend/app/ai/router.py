from __future__ import annotations

import asyncio
import json
import logging
import random
from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol, TypeVar

from google import genai
from google.genai import errors as genai_errors
from google.genai import types
from langchain_core.tools import BaseTool
from pydantic import BaseModel

from app.ai.config import AiConfig
from app.core.errors import AppError, QuotaExhaustedError

_TRANSIENT_TRANSPORT_LIST: list[type[BaseException]] = [TimeoutError, ConnectionError]
try:
    import httpx

    _TRANSIENT_TRANSPORT_LIST.append(httpx.TransportError)
except ImportError:
    pass
try:
    import httpx2

    _TRANSIENT_TRANSPORT_LIST.append(httpx2.TransportError)
except ImportError:
    pass

_TRANSIENT_TRANSPORT_ERRORS: tuple[type[BaseException], ...] = tuple(_TRANSIENT_TRANSPORT_LIST)
_RECOVERABLE_ERRORS: tuple[type[BaseException], ...] = (
    genai_errors.APIError,
    *_TRANSIENT_TRANSPORT_ERRORS,
)

logger = logging.getLogger(__name__)
T = TypeVar("T", bound=BaseModel)


@dataclass(frozen=True)
class ModelToolCall:
    id: str
    name: str
    args: dict[str, Any]


@dataclass(frozen=True)
class ToolStepResult:
    text: str
    tool_calls: list[ModelToolCall] = field(default_factory=list)
    model_used: str = ""
    raw_parts: list[Any] = field(default_factory=list)


class ModelRouterProtocol(Protocol):
    async def generate_structured(
        self,
        *,
        system_instruction: str,
        prompt: str,
        response_model: type[T],
        thinking_level: str | None = None,
        max_output_tokens: int | None = None,
    ) -> tuple[T, str]: ...

    async def generate_with_tools(
        self,
        *,
        system_instruction: str,
        contents: list[dict[str, Any]],
        tools: Sequence[BaseTool],
        thinking_level: str | None = None,
        max_output_tokens: int | None = None,
    ) -> ToolStepResult: ...

    async def stream_text(
        self,
        *,
        system_instruction: str,
        prompt: str,
        thinking_level: str | None = None,
        max_output_tokens: int | None = None,
    ) -> AsyncIterator[tuple[str, str]]: ...


def _to_thinking_level(level: str) -> types.ThinkingLevel:
    normalized = level.upper()
    mapping = {
        "MINIMAL": types.ThinkingLevel.MINIMAL,
        "LOW": types.ThinkingLevel.LOW,
        "MEDIUM": types.ThinkingLevel.MEDIUM,
        "HIGH": types.ThinkingLevel.HIGH,
        "XHIGH": types.ThinkingLevel.XHIGH,
    }
    return mapping.get(normalized, types.ThinkingLevel.LOW)


def _strip_json_fences(raw: str) -> str:
    text = raw.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        text = "\n".join(lines).strip()
    return text


def _classify_api_error(exc: Exception) -> tuple[bool, bool, str]:
    """Return (is_rate_limit_429, is_transient_5xx, summary)."""
    msg = str(exc)
    if isinstance(exc, _TRANSIENT_TRANSPORT_ERRORS):
        return False, True, f"Transient transport error ({type(exc).__name__}): {msg[:200]}"

    code = getattr(exc, "code", None)
    status = str(getattr(exc, "status", "") or "").upper()

    if code == 429 or "RESOURCE_EXHAUSTED" in status or "429" in msg:
        return True, False, f"429 quota/rate limit: {msg[:200]}"
    if isinstance(code, int) and 500 <= code < 600:
        return False, True, f"{code} transient error: {msg[:200]}"
    if any(k in msg.upper() for k in ("UNAVAILABLE", "INTERNAL", "DEADLINE_EXCEEDED", "TIMEOUT")):
        return False, True, f"Transient error: {msg[:200]}"
    return False, False, msg[:250]


def _langchain_tool_to_gemini_declaration(tool: BaseTool) -> types.FunctionDeclaration:
    schema: dict[str, Any] = {}
    if tool.args_schema is not None:
        if isinstance(tool.args_schema, type) and issubclass(tool.args_schema, BaseModel):
            schema = tool.args_schema.model_json_schema()
        elif isinstance(tool.args_schema, dict):
            schema = tool.args_schema
    return types.FunctionDeclaration(
        name=tool.name,
        description=tool.description or tool.name,
        parameters_json_schema=schema if schema else {"type": "object", "properties": {}},
    )


def _supports_thinking_level(model_name: str) -> bool:
    """Apply thinking_level to Gemini 3/4/Helium/Hydrogen series; gracefully skip if rejected."""
    lower = model_name.lower()
    return any(
        token in lower
        for token in ("helium", "hydrogen", "neon", "argon", "carbon", "gemini-3", "gemini-4")
    )


class FreeTierModelRouter:
    """Quota-aware router wrapping google-genai with model fallback cascade.

    Fallback chain (configurable via .env):
      gemini-helium -> gemini-4-hydrogen -> gemini-3.8-flash -> gemini-3.5-flash-lite
    """

    def __init__(self, config: AiConfig, client: genai.Client | None = None) -> None:
        self.config = config
        self._client = client

    def _get_client(self) -> genai.Client:
        if self._client is None:
            if not self.config.api_key:
                raise AppError(
                    message="GEMINI_API_KEY is not configured. Add it to your .env file to enable AI features.",
                    status_code=503,
                    code="AI_NOT_CONFIGURED",
                )
            self._client = genai.Client(api_key=self.config.api_key)
        return self._client

    def _build_config(
        self,
        *,
        model_name: str,
        system_instruction: str,
        thinking_level: str | None,
        max_output_tokens: int,
        response_schema: dict[str, Any] | None = None,
        tools: Sequence[BaseTool] | None = None,
    ) -> types.GenerateContentConfig:
        kwargs: dict[str, Any] = {
            "system_instruction": system_instruction,
            "max_output_tokens": max_output_tokens,
        }
        if thinking_level and _supports_thinking_level(model_name):
            kwargs["thinking_config"] = types.ThinkingConfig(
                thinking_level=_to_thinking_level(thinking_level)
            )
        if response_schema is not None:
            kwargs["response_mime_type"] = "application/json"
            kwargs["response_json_schema"] = response_schema
        if tools:
            declarations = [_langchain_tool_to_gemini_declaration(t) for t in tools]
            kwargs["tools"] = [types.Tool(function_declarations=declarations)]
        return types.GenerateContentConfig(**kwargs)

    async def _bounded_backoff(self, attempt: int) -> None:
        delay = min(1.5, 0.25 * (2**attempt) + random.uniform(0.05, 0.2))
        await asyncio.sleep(delay)

    async def generate_structured(
        self,
        *,
        system_instruction: str,
        prompt: str,
        response_model: type[T],
        thinking_level: str | None = None,
        max_output_tokens: int | None = None,
    ) -> tuple[T, str]:
        client = self._get_client()
        level = thinking_level or self.config.batch_thinking_level
        tokens = max_output_tokens or self.config.max_output_tokens_batch
        schema = response_model.model_json_schema()

        attempts_log: list[str] = []
        last_error: Exception | None = None
        saw_quota = False

        for model_name in self.config.model_chain:
            # Max 1 retry per model for transient 429/5xx, then immediately cascade
            for attempt in range(2):
                try:
                    cfg = self._build_config(
                        model_name=model_name,
                        system_instruction=system_instruction,
                        thinking_level=level,
                        max_output_tokens=tokens,
                        response_schema=schema,
                    )
                    resp = await asyncio.wait_for(
                        client.aio.models.generate_content(
                            model=model_name,
                            contents=prompt,
                            config=cfg,
                        ),
                        timeout=self.config.request_timeout_seconds,
                    )
                    raw_text = _strip_json_fences(resp.text or "")
                    data = json.loads(raw_text)
                    parsed = response_model.model_validate(data)
                    return parsed, model_name
                except _RECOVERABLE_ERRORS as exc:
                    last_error = exc
                    is_429, is_5xx, summary = _classify_api_error(exc)
                    logger.warning(
                        "AI structured call failed on %s (attempt %d): %s",
                        model_name,
                        attempt + 1,
                        summary,
                    )
                    attempts_log.append(f"{model_name}: {summary}")
                    if is_429:
                        saw_quota = True
                        # Immediately cascade to next model on 429 (don't burn extra RPM retries)
                        break
                    if is_5xx and attempt == 0:
                        await self._bounded_backoff(attempt)
                        continue
                    if is_5xx:
                        break
                    # Unsupported thinking_level / invalid arg on specific model -> cascade cleanly
                    break
                except (json.JSONDecodeError, ValueError) as exc:
                    last_error = exc
                    attempts_log.append(f"{model_name}: invalid JSON ({exc})")
                    logger.warning("AI returned malformed JSON on %s: %s", model_name, exc)
                    break

        if saw_quota:
            raise QuotaExhaustedError(
                details={"models_tried": attempts_log, "hint": "Free-tier RPM/RPD quota resets shortly or at midnight PT."}
            )
        raise AppError(
            message=f"AI generation failed across all models: {last_error}",
            status_code=502,
            code="AI_GENERATION_FAILED",
            details={"models_tried": attempts_log},
        )

    async def generate_with_tools(
        self,
        *,
        system_instruction: str,
        contents: list[dict[str, Any]],
        tools: Sequence[BaseTool],
        thinking_level: str | None = None,
        max_output_tokens: int | None = None,
    ) -> ToolStepResult:
        """Invoke Gemini with native function calling derived from LangChain @tool schemas."""
        client = self._get_client()
        level = thinking_level or self.config.assist_thinking_level
        tokens = max_output_tokens or self.config.max_output_tokens_assist

        attempts_log: list[str] = []
        last_error: Exception | None = None
        saw_quota = False

        gemini_contents = [
            types.Content(
                role=msg["role"],
                parts=[
                    types.Part.from_text(text=p["text"])
                    if "text" in p
                    else (
                        types.Part.from_function_call(name=p["function_call"]["name"], args=p["function_call"]["args"])
                        if "function_call" in p
                        else types.Part.from_function_response(
                            name=p["function_response"]["name"],
                            response=p["function_response"]["response"],
                        )
                    )
                    for p in msg["parts"]
                ],
            )
            for msg in contents
        ]

        for model_name in self.config.model_chain:
            for attempt in range(2):
                try:
                    cfg = self._build_config(
                        model_name=model_name,
                        system_instruction=system_instruction,
                        thinking_level=level,
                        max_output_tokens=tokens,
                        tools=tools,
                    )
                    resp = await asyncio.wait_for(
                        client.aio.models.generate_content(
                            model=model_name,
                            contents=gemini_contents,
                            config=cfg,
                        ),
                        timeout=self.config.request_timeout_seconds,
                    )
                    tool_calls: list[ModelToolCall] = []
                    text_parts: list[str] = []
                    candidates = resp.candidates or []
                    if candidates and candidates[0].content and candidates[0].content.parts:
                        for idx, part in enumerate(candidates[0].content.parts):
                            fc = getattr(part, "function_call", None)
                            if fc and fc.name:
                                tool_calls.append(
                                    ModelToolCall(
                                        id=getattr(fc, "id", None) or f"call_{idx}_{fc.name}",
                                        name=fc.name,
                                        args=dict(fc.args or {}),
                                    )
                                )
                            elif getattr(part, "text", None):
                                text_parts.append(part.text)
                    return ToolStepResult(
                        text="".join(text_parts),
                        tool_calls=tool_calls,
                        model_used=model_name,
                    )
                except _RECOVERABLE_ERRORS as exc:
                    last_error = exc
                    is_429, is_5xx, summary = _classify_api_error(exc)
                    logger.warning(
                        "AI tool-calling failed on %s (attempt %d): %s",
                        model_name,
                        attempt + 1,
                        summary,
                    )
                    attempts_log.append(f"{model_name}: {summary}")
                    if is_429:
                        saw_quota = True
                        break
                    if is_5xx and attempt == 0:
                        await self._bounded_backoff(attempt)
                        continue
                    break

        if saw_quota:
            raise QuotaExhaustedError(details={"models_tried": attempts_log})
        raise AppError(
            message=f"AI tool-calling failed across all models: {last_error}",
            status_code=502,
            code="AI_TOOL_CALL_FAILED",
            details={"models_tried": attempts_log},
        )

    async def stream_text(
        self,
        *,
        system_instruction: str,
        prompt: str,
        thinking_level: str | None = None,
        max_output_tokens: int | None = None,
    ) -> AsyncIterator[tuple[str, str]]:
        """Yield (chunk_text, model_used) with cascade on 429/5xx before output begins."""
        client = self._get_client()
        level = thinking_level or self.config.assist_thinking_level
        tokens = max_output_tokens or self.config.max_output_tokens_assist

        attempts_log: list[str] = []
        last_error: Exception | None = None
        saw_quota = False

        for model_name in self.config.model_chain:
            emitted_any = False
            for attempt in range(2):
                try:
                    cfg = self._build_config(
                        model_name=model_name,
                        system_instruction=system_instruction,
                        thinking_level=level,
                        max_output_tokens=tokens,
                    )
                    stream = await asyncio.wait_for(
                        client.aio.models.generate_content_stream(
                            model=model_name,
                            contents=prompt,
                            config=cfg,
                        ),
                        timeout=self.config.request_timeout_seconds,
                    )
                    async for chunk in stream:
                        text = getattr(chunk, "text", None) or ""
                        if text:
                            emitted_any = True
                            yield text, model_name
                    if emitted_any:
                        return
                    # Empty stream -> treat as error and try next model
                    attempts_log.append(f"{model_name}: empty stream")
                    break
                except _RECOVERABLE_ERRORS as exc:
                    last_error = exc
                    is_429, is_5xx, summary = _classify_api_error(exc)
                    logger.warning(
                        "AI stream failed on %s (attempt %d, emitted=%s): %s",
                        model_name,
                        attempt + 1,
                        emitted_any,
                        summary,
                    )
                    attempts_log.append(f"{model_name}: {summary}")
                    if emitted_any:
                        raise AppError(
                            message="AI stream was interrupted mid-response.",
                            status_code=502,
                            code="AI_STREAM_INTERRUPTED",
                        ) from exc
                    if is_429:
                        saw_quota = True
                        break
                    if is_5xx and attempt == 0:
                        await self._bounded_backoff(attempt)
                        continue
                    break

        if saw_quota:
            raise QuotaExhaustedError(
                details={"models_tried": attempts_log, "hint": "Free-tier quota exhausted; retry after quota reset."}
            )
        raise AppError(
            message=f"AI streaming failed across all models: {last_error}",
            status_code=502,
            code="AI_STREAM_FAILED",
            details={"models_tried": attempts_log},
        )
