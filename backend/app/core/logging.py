from __future__ import annotations

import json
import logging
import re
import traceback
from contextvars import ContextVar
from datetime import UTC, datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any

request_id_var: ContextVar[str | None] = ContextVar("request_id", default=None)
user_id_var: ContextVar[str | None] = ContextVar("user_id", default=None)
http_method_var: ContextVar[str | None] = ContextVar("http_method", default=None)
http_path_var: ContextVar[str | None] = ContextVar("http_path", default=None)

REDACTED = "[REDACTED]"

_SENSITIVE_KEY_PARTS = (
    "password",
    "passwd",
    "secret",
    "pepper",
    "authorization",
    "cookie",
    "set-cookie",
    "token",
    "api_key",
    "apikey",
    "gemini_api_key",
    "credential",
    "private_key",
)

_BEARER_RE = re.compile(r"(Bearer\s+)[A-Za-z0-9\-._~+/]+=*", re.IGNORECASE)
_GOOGLE_KEY_RE = re.compile(r"AIza[0-9A-Za-z\-_]{20,}")
_HASH_RE = re.compile(r"\$(?:argon2(?:id|i|d)|2[aby])\$[^\s\"']+")
_JWT_RE = re.compile(r"\beyJ[A-Za-z0-9\-_]+\.[A-Za-z0-9\-_]+\.[A-Za-z0-9\-_]+\b")
_KV_SECRET_RE = re.compile(
    r"((?:password|confirm_password|current_password|new_password|confirm_new_password|"
    r"access_token|refresh_token|authorization|cookie|api_key|pepper|secret)\s*[\"']?\s*[:=]\s*[\"']?)"
    r"([^\"',\s}]+)",
    re.IGNORECASE,
)

_STANDARD_RECORD_ATTRS = frozenset(
    {
        "name",
        "msg",
        "args",
        "levelname",
        "levelno",
        "pathname",
        "filename",
        "module",
        "exc_info",
        "exc_text",
        "stack_info",
        "lineno",
        "funcName",
        "created",
        "msecs",
        "relativeCreated",
        "thread",
        "threadName",
        "processName",
        "process",
        "message",
        "asctime",
        "taskName",
    }
)

_ANSI_COLORS = {
    "DEBUG": "\033[36m",
    "INFO": "\033[32m",
    "WARNING": "\033[33m",
    "ERROR": "\033[31m",
    "CRITICAL": "\033[35m",
}
_ANSI_RESET = "\033[0m"


def _is_sensitive_key(key: str) -> bool:
    lowered = key.lower().replace("-", "_")
    # Safe non-secret metadata keys
    if lowered in ("token_version", "token_type"):
        return False
    return any(part in lowered for part in _SENSITIVE_KEY_PARTS)


def scrub_text(text: str) -> str:
    if not text:
        return text
    out = _BEARER_RE.sub(r"\1[REDACTED]", text)
    out = _GOOGLE_KEY_RE.sub("[REDACTED_API_KEY]", out)
    out = _HASH_RE.sub("[REDACTED_HASH]", out)
    out = _JWT_RE.sub("[REDACTED_JWT]", out)
    out = _KV_SECRET_RE.sub(r"\1[REDACTED]", out)
    return out


def redact_data(value: Any, _depth: int = 0) -> Any:
    """Recursively scrub secrets and credentials from structured log payloads."""
    if _depth > 8:
        return "[TRUNCATED]"
    if isinstance(value, dict):
        result: dict[str, Any] = {}
        for k, v in value.items():
            key_str = str(k)
            if _is_sensitive_key(key_str):
                result[key_str] = REDACTED
            else:
                result[key_str] = redact_data(v, _depth + 1)
        return result
    if isinstance(value, (list, tuple)):
        return [redact_data(item, _depth + 1) for item in value]
    if isinstance(value, str):
        return scrub_text(value)
    if isinstance(value, (int, float, bool)) or value is None:
        return value
    return scrub_text(str(value))


def _build_log_payload(record: logging.LogRecord) -> dict[str, Any]:
    timestamp = datetime.fromtimestamp(record.created, tz=UTC).isoformat()
    raw_event = record.getMessage()

    payload: dict[str, Any] = {
        "timestamp": timestamp,
        "level": record.levelname,
        "logger": record.name,
        "event": scrub_text(raw_event),
        "request_id": getattr(record, "request_id", None) or request_id_var.get(),
        "user_id": getattr(record, "user_id", None) or user_id_var.get(),
        "http_method": getattr(record, "http_method", None) or http_method_var.get(),
        "path": getattr(record, "path", None) or http_path_var.get(),
        "status_code": getattr(record, "status_code", None),
        "duration_ms": getattr(record, "duration_ms", None),
    }

    # Include extra structured fields safely with redaction
    extras: dict[str, Any] = {}
    for k, v in record.__dict__.items():
        if k in _STANDARD_RECORD_ATTRS or k in payload or k.startswith("_"):
            continue
        extras[k] = v
    if extras:
        redacted_extras = redact_data(extras)
        if isinstance(redacted_extras, dict):
            for k, v in redacted_extras.items():
                if k == "error" and isinstance(v, dict):
                    payload["error"] = v
                else:
                    payload[k] = v

    if record.exc_info and record.exc_info[0] is not None:
        exc_type, exc_val, exc_tb = record.exc_info
        tb_text = "".join(traceback.format_exception(exc_type, exc_val, exc_tb))
        payload["error"] = {
            "type": exc_type.__name__,
            "message": scrub_text(str(exc_val)),
            "traceback": scrub_text(tb_text),
        }

    return payload


class JsonLogFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = _build_log_payload(record)
        return json.dumps(payload, default=str, ensure_ascii=False)


class ConsoleLogFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = _build_log_payload(record)
        color = _ANSI_COLORS.get(payload["level"], "")
        ts = payload["timestamp"]
        req_id = payload.get("request_id") or "-"
        method = payload.get("http_method") or ""
        path = payload.get("path") or ""
        status = payload.get("status_code")
        dur = payload.get("duration_ms")

        meta_parts = [f"req={req_id[:8]}" if req_id != "-" else "req=-"]
        if payload.get("user_id"):
            meta_parts.append(f"user={payload['user_id']}")
        if method and path:
            http_part = f"{method} {path}"
            if status is not None:
                http_part += f" {status}"
            if dur is not None:
                http_part += f" {dur}ms"
            meta_parts.append(http_part)

        line = (
            f"{ts} {color}{payload['level']:<8}{_ANSI_RESET} "
            f"[{payload['logger']}] ({' '.join(meta_parts)}) {payload['event']}"
        )
        if payload.get("error"):
            err = payload["error"]
            line += f"\n  error={err.get('type')}: {err.get('message')}"
            if err.get("traceback"):
                line += f"\n{err['traceback'].rstrip()}"
        return line


def configure_logging(
    *,
    log_format: str = "console",
    log_level: str = "INFO",
    log_dir: str = "logs",
) -> None:
    """Configure application-wide structured logging."""
    level = getattr(logging, log_level.upper(), logging.INFO)
    root = logging.getLogger()
    root.setLevel(level)

    # Clear existing handlers to stay idempotent across reloads/tests
    for existing in list(root.handlers):
        root.removeHandler(existing)

    stream_handler = logging.StreamHandler()
    stream_handler.setLevel(level)
    if log_format.lower() == "json":
        stream_handler.setFormatter(JsonLogFormatter())
    else:
        stream_handler.setFormatter(ConsoleLogFormatter())
    root.addHandler(stream_handler)

    if log_format.lower() == "json":
        target_dir = Path(log_dir)
        target_dir.mkdir(parents=True, exist_ok=True)
        err_handler = RotatingFileHandler(
            target_dir / "errors.jsonl",
            maxBytes=5 * 1024 * 1024,
            backupCount=5,
            encoding="utf-8",
        )
        err_handler.setLevel(logging.ERROR)
        err_handler.setFormatter(JsonLogFormatter())
        root.addHandler(err_handler)

    # Reduce noisy third-party loggers while keeping app logs crisp
    for noisy in ("uvicorn.access", "httpx", "httpcore", "pymongo.topology", "pymongo.connection"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
