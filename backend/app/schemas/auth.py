from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator

from app.core.password_policy import MAX_PASSWORD_LENGTH, validate_password_strength
from app.schemas.common import ApiSchema, ThemePreference

UserRole = Literal["user", "admin"]


class StrictAuthSchema(BaseModel):
    """Strict input schema: forbids unknown fields (mass-assignment guard) and preserves password whitespace."""

    model_config = ConfigDict(
        populate_by_name=True,
        str_strip_whitespace=False,
        extra="forbid",
    )


class UserPreferences(ApiSchema):
    theme: ThemePreference = "system"
    reduced_motion: bool = False


class SignupRequest(StrictAuthSchema):
    name: str = Field(min_length=1, max_length=100)
    email: EmailStr
    password: str = Field(min_length=1, max_length=MAX_PASSWORD_LENGTH)
    confirm_password: str = Field(min_length=1, max_length=MAX_PASSWORD_LENGTH)

    @field_validator("name")
    @classmethod
    def clean_name(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("Please enter your name.")
        return cleaned

    @field_validator("email")
    @classmethod
    def lowercase_email(cls, v: EmailStr) -> str:
        return str(v).strip().lower()

    @model_validator(mode="after")
    def verify_password_rules(self) -> SignupRequest:
        if self.password != self.confirm_password:
            raise ValueError("Passwords do not match.")
        violations = validate_password_strength(
            self.password,
            name=self.name,
            email=str(self.email),
        )
        if violations:
            raise ValueError(violations[0])
        return self


class LoginRequest(StrictAuthSchema):
    email: EmailStr
    password: str = Field(min_length=1, max_length=MAX_PASSWORD_LENGTH)

    @field_validator("email")
    @classmethod
    def lowercase_email(cls, v: EmailStr) -> str:
        return str(v).strip().lower()


class ForgotPasswordRequest(StrictAuthSchema):
    email: EmailStr

    @field_validator("email")
    @classmethod
    def lowercase_email(cls, v: EmailStr) -> str:
        return str(v).strip().lower()


class ResetPasswordRequest(StrictAuthSchema):
    token: str = Field(min_length=10, max_length=256)
    new_password: str = Field(min_length=1, max_length=MAX_PASSWORD_LENGTH)
    confirm_new_password: str = Field(min_length=1, max_length=MAX_PASSWORD_LENGTH)

    @model_validator(mode="after")
    def verify_new_password(self) -> ResetPasswordRequest:
        if self.new_password != self.confirm_new_password:
            raise ValueError("Passwords do not match.")
        violations = validate_password_strength(self.new_password)
        if violations:
            raise ValueError(violations[0])
        return self


class UserUpdateRequest(StrictAuthSchema):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    preferences: UserPreferences | None = None

    @field_validator("name")
    @classmethod
    def clean_optional_name(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("Name cannot be empty.")
        return cleaned


class UpdateEmailRequest(StrictAuthSchema):
    current_password: str = Field(min_length=1, max_length=MAX_PASSWORD_LENGTH)
    new_email: EmailStr

    @field_validator("new_email")
    @classmethod
    def lowercase_new_email(cls, v: EmailStr) -> str:
        return str(v).strip().lower()


class UpdatePasswordRequest(StrictAuthSchema):
    current_password: str = Field(min_length=1, max_length=MAX_PASSWORD_LENGTH)
    new_password: str = Field(min_length=1, max_length=MAX_PASSWORD_LENGTH)
    confirm_new_password: str = Field(min_length=1, max_length=MAX_PASSWORD_LENGTH)

    @model_validator(mode="after")
    def verify_update_password(self) -> UpdatePasswordRequest:
        if self.new_password != self.confirm_new_password:
            raise ValueError("New passwords do not match.")
        if self.new_password == self.current_password:
            raise ValueError("New password must be different from your current password.")
        violations = validate_password_strength(self.new_password)
        if violations:
            raise ValueError(violations[0])
        return self


class UserOut(ApiSchema):
    id: str
    name: str
    email: str
    role: UserRole = "user"
    preferences: UserPreferences
    created_at: datetime


class AuthResponse(ApiSchema):
    user: UserOut


class TokenPairResponse(ApiSchema):
    authenticated: bool = True
    user: UserOut


class ForgotPasswordResponse(ApiSchema):
    message: str
