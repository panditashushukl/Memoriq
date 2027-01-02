from __future__ import annotations

import logging
import re
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint

from app.ai.service import AiService
from app.api.v1.router import api_router
from app.core.bootstrap import bootstrap_admin_account
from app.core.config import Settings, get_settings
from app.core.database import db_manager
from app.core.errors import AppError
from app.core.logging import (
    configure_logging,
    http_method_var,
    http_path_var,
    redact_data,
    request_id_var,
    user_id_var,
)
from app.services.email_service import EmailSenderProtocol, SmtpEmailSender
from app.services.image_search_service import ImageSearchProvider, build_image_search_provider
from app.services.image_storage import ImageStorageBackend, build_image_storage_backend

logger = logging.getLogger(__name__)
_SAFE_REQ_ID_RE = re.compile(r"^[A-Za-z0-9\-_]{8,64}$")
_DOCS_PATHS = ("/docs", "/redoc", "/openapi.json")


class RequestContextMiddleware(BaseHTTPMiddleware):
    """Assigns correlation request_id, logs structured HTTP access entries, and echoes X-Request-ID."""

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        incoming = request.headers.get("x-request-id", "").strip()
        req_id = incoming if _SAFE_REQ_ID_RE.match(incoming) else uuid4().hex

        tok_rid = request_id_var.set(req_id)
        tok_uid = user_id_var.set(None)
        tok_method = http_method_var.set(request.method)
        tok_path = http_path_var.set(request.url.path)
        request.state.request_id = req_id
        request.state.http_method = request.method
        request.state.http_path = request.url.path

        start = time.perf_counter()
        status_code = 500
        try:
            response = await call_next(request)
            status_code = response.status_code
            response.headers["X-Request-ID"] = req_id
            return response
        finally:
            duration_ms = round((time.perf_counter() - start) * 1000, 2)
            # Avoid noisy logs on SSE keep-alive or health checks unless slow/failed
            log_level = logging.INFO
            if request.url.path.endswith("/health") and status_code < 400:
                log_level = logging.DEBUG
            elif status_code >= 500:
                log_level = logging.ERROR
            elif status_code >= 400:
                log_level = logging.WARNING
            logger.log(
                log_level,
                "http_request",
                extra={
                    "status_code": status_code,
                    "duration_ms": duration_ms,
                },
            )
            request_id_var.reset(tok_rid)
            user_id_var.reset(tok_uid)
            http_method_var.reset(tok_method)
            http_path_var.reset(tok_path)


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Applies OWASP defense-in-depth HTTP security headers to every API response."""

    def __init__(self, app: Any, *, is_production: bool = False) -> None:
        super().__init__(app)
        self.is_production = is_production

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        if self.is_production or request.url.scheme == "https":
            response.headers.setdefault(
                "Strict-Transport-Security",
                "max-age=31536000; includeSubDomains",
            )
        if not request.url.path.startswith(_DOCS_PATHS):
            response.headers.setdefault(
                "Content-Security-Policy",
                "default-src 'none'; frame-ancestors 'none'; base-uri 'none'",
            )
        return response


def _sanitize_validation_errors(errors: list[Any]) -> tuple[str, list[dict[str, str]]]:
    details: list[dict[str, str]] = []
    for err in errors:
        loc_parts = [str(p) for p in err.get("loc", []) if p != "body"]
        field = ".".join(loc_parts) or "input"
        raw_msg = str(err.get("msg", "Invalid value."))
        # Strip Pydantic's internal "Value error, " prefix for friendlier copy
        clean_msg = raw_msg.removeprefix("Value error, ").strip()
        if "email address" in clean_msg.lower() or err.get("type") == "value_error.email":
            clean_msg = "Please enter a valid email address."
        elif err.get("type") == "extra_forbidden":
            clean_msg = "Unexpected field provided."
        elif "string_too_short" in str(err.get("type", "")):
            clean_msg = f"Please enter a valid value for {field.replace('_', ' ')}."
        details.append({"field": field, "message": clean_msg})

    summary = details[0]["message"] if len(details) == 1 else "Please check the highlighted fields and try again."
    return summary, details


def create_app(
    settings: Settings | None = None,
    ai_service: AiService | None = None,
    email_sender: EmailSenderProtocol | None = None,
    image_storage: ImageStorageBackend | None = None,
    image_search_provider: ImageSearchProvider | None = None,
) -> FastAPI:
    cfg = settings or get_settings()
    configure_logging(
        log_format=cfg.log_format,
        log_level=cfg.log_level,
        log_dir=cfg.log_dir,
    )
    resolved_storage = image_storage or build_image_storage_backend(cfg)
    resolved_search = image_search_provider or build_image_search_provider(cfg)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        db = await db_manager.connect(cfg)
        await bootstrap_admin_account(db, cfg)
        if ai_service is not None:
            app.state.ai_service = ai_service
        else:
            app.state.ai_service = AiService.from_settings(
                cfg,
                image_storage=resolved_storage,
                image_search_provider=resolved_search,
            )
        logger.info("Application started", extra={"environment": cfg.environment})
        yield
        await db_manager.close()
        logger.info("Application stopped")

    app = FastAPI(
        title=cfg.app_name,
        version=cfg.app_version,
        description="Memoriq spaced-repetition API",
        docs_url=None if cfg.is_production else "/docs",
        redoc_url=None if cfg.is_production else "/redoc",
        lifespan=lifespan,
    )
    app.state.image_storage = resolved_storage
    app.state.image_search_provider = resolved_search
    app.state.ai_service = ai_service or AiService.from_settings(
        cfg,
        image_storage=resolved_storage,
        image_search_provider=resolved_search,
    )
    app.state.email_sender = email_sender or SmtpEmailSender(cfg)
    if settings is not None:
        app.dependency_overrides[get_settings] = lambda: cfg

    # Middleware order: outer-most executes first (RequestContext wraps CORS & SecurityHeaders)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.cors_origin_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-Request-ID", "Accept"],
        expose_headers=["X-Request-ID", "Content-Disposition"],
    )
    app.add_middleware(SecurityHeadersMiddleware, is_production=cfg.is_production)
    app.add_middleware(RequestContextMiddleware)

    @app.exception_handler(AppError)
    async def handle_app_error(_request: Request, exc: AppError) -> JSONResponse:
        if exc.status_code >= 500:
            logger.error(
                "application_error",
                extra={
                    "status_code": exc.status_code,
                    "error_code": exc.code,
                    "error_details": redact_data(exc.details),
                },
            )
        safe_message = (
            exc.message
            if exc.status_code < 500
            else "Something went wrong on our end. Please try again in a moment."
        )
        content: dict[str, Any] = {
            "error": {
                "code": exc.code,
                "message": safe_message,
                "request_id": request_id_var.get(),
            }
        }
        if exc.status_code < 500 and exc.details is not None:
            content["error"]["details"] = exc.details
        return JSONResponse(status_code=exc.status_code, content=content)

    @app.exception_handler(HTTPException)
    async def handle_http_exception(_request: Request, exc: HTTPException) -> JSONResponse:
        logger.warning(
            "http_exception",
            extra={"status_code": exc.status_code, "detail": redact_data(exc.detail)},
        )
        msg = (
            str(exc.detail)
            if isinstance(exc.detail, str) and exc.status_code < 500
            else "The request could not be completed."
        )
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "error": {
                    "code": f"HTTP_{exc.status_code}",
                    "message": msg,
                    "request_id": request_id_var.get(),
                }
            },
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(_request: Request, exc: RequestValidationError) -> JSONResponse:
        # Log redacted field metadata only (never log raw password values!)
        redacted_errs = redact_data(
            [{"loc": e.get("loc"), "type": e.get("type"), "msg": e.get("msg")} for e in exc.errors()]
        )
        logger.warning(
            "validation_error",
            extra={"status_code": 422, "errors": redacted_errs},
        )
        summary, details = _sanitize_validation_errors(list(exc.errors()))
        return JSONResponse(
            status_code=422,
            content={
                "error": {
                    "code": "VALIDATION_ERROR",
                    "message": summary,
                    "details": details,
                    "request_id": request_id_var.get(),
                }
            },
        )

    @app.exception_handler(Exception)
    async def handle_unexpected_error(request: Request, _exc: Exception) -> JSONResponse:
        req_id = request_id_var.get() or getattr(request.state, "request_id", None)
        logger.exception(
            "unhandled_exception",
            extra={
                "request_id": req_id,
                "http_method": http_method_var.get() or getattr(request.state, "http_method", request.method),
                "path": http_path_var.get() or getattr(request.state, "http_path", request.url.path),
                "status_code": 500,
            },
        )
        headers = {"X-Request-ID": req_id} if req_id else None
        return JSONResponse(
            status_code=500,
            headers=headers,
            content={
                "error": {
                    "code": "INTERNAL_ERROR",
                    "message": "Something went wrong on our end. Please try again in a moment.",
                    "request_id": req_id,
                }
            },
        )

    app.include_router(api_router)
    return app


app = create_app()
