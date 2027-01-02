from __future__ import annotations

from typing import Any

from fastapi import status


class AppError(Exception):
    def __init__(
        self,
        message: str,
        status_code: int = status.HTTP_400_BAD_REQUEST,
        code: str = "BAD_REQUEST",
        details: Any | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.code = code
        self.details = details


class NotFoundError(AppError):
    def __init__(self, message: str = "Resource not found.", code: str = "NOT_FOUND") -> None:
        super().__init__(message=message, status_code=status.HTTP_404_NOT_FOUND, code=code)


class UnauthorizedError(AppError):
    def __init__(self, message: str = "Please sign in to continue.", code: str = "UNAUTHORIZED") -> None:
        super().__init__(message=message, status_code=status.HTTP_401_UNAUTHORIZED, code=code)


class ForbiddenError(AppError):
    def __init__(self, message: str = "You do not have permission to perform this action.", code: str = "FORBIDDEN") -> None:
        super().__init__(message=message, status_code=status.HTTP_403_FORBIDDEN, code=code)


class ConflictError(AppError):
    def __init__(self, message: str = "This resource already exists.", code: str = "CONFLICT") -> None:
        super().__init__(message=message, status_code=status.HTTP_409_CONFLICT, code=code)


class ValidationAppError(AppError):
    def __init__(
        self,
        message: str = "Please check the highlighted fields and try again.",
        details: Any | None = None,
        code: str = "VALIDATION_ERROR",
    ) -> None:
        super().__init__(
            message=message,
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            code=code,
            details=details,
        )


class RateLimitError(AppError):
    def __init__(
        self,
        message: str = "You're sending requests too quickly. Please wait a moment and try again.",
        code: str = "429_RATE_LIMITED",
        details: Any | None = None,
    ) -> None:
        super().__init__(
            message=message,
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            code=code,
            details=details,
        )


class QuotaExhaustedError(AppError):
    def __init__(
        self,
        message: str = "Our study assistant is temporarily busy. Please try again in a few minutes.",
        code: str = "429_QUOTA_EXHAUSTED",
        details: Any | None = None,
    ) -> None:
        super().__init__(
            message=message,
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            code=code,
            details=details,
        )
