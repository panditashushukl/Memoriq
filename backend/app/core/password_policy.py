"""Strong password policy enforcement (length, complexity, personal-info & breach checks)."""

from __future__ import annotations

import re

from zxcvbn import zxcvbn

MIN_PASSWORD_LENGTH = 12
MAX_PASSWORD_LENGTH = 128

_COMMON_PASSWORDS = frozenset(
    {
        "password123!",
        "password1234",
        "password1234!",
        "password!123",
        "p@ssw0rd1234",
        "p@ssword1234",
        "admin123456!",
        "administrator1!",
        "welcome1234!",
        "qwerty12345!",
        "qwertyuiop1!",
        "letmein1234!",
        "iloveyou123!",
        "changeme123!",
        "123456789012",
        "1234567890a!",
        "abc12345678!",
        "abcd1234!@#$",
        "supersecret1!",
        "trustno1234!",
        "football123!",
        "baseball123!",
        "master12345!",
        "dragon12345!",
        "monkey12345!",
        "sunshine123!",
        "princess123!",
        "shadow12345!",
        "memoriq1234!",
        "memoriq12345!",
        "memoriqdemo123!",
        "strongpass123!",
        "testpassword1!",
        "summer2026!!",
        "winter2026!!",
        "spring2027!!",
        "summer2027!!",
    }
)


def validate_password_strength(
    password: str,
    *,
    name: str | None = None,
    email: str | None = None,
) -> list[str]:
    """Return a list of human-readable policy violations (empty list = strong password)."""
    errors: list[str] = []

    if len(password) < MIN_PASSWORD_LENGTH:
        errors.append(f"Password must be at least {MIN_PASSWORD_LENGTH} characters long.")
    if len(password) > MAX_PASSWORD_LENGTH:
        errors.append(f"Password must be at most {MAX_PASSWORD_LENGTH} characters long.")

    if not re.search(r"[A-Z]", password):
        errors.append("Password must include at least one uppercase letter.")
    if not re.search(r"[a-z]", password):
        errors.append("Password must include at least one lowercase letter.")
    if not re.search(r"\d", password):
        errors.append("Password must include at least one number.")
    if not re.search(r"[^A-Za-z0-9]", password):
        errors.append("Password must include at least one symbol.")

    lowered = password.lower()
    if lowered in _COMMON_PASSWORDS or re.sub(r"[^a-z]", "", lowered) in (
        "password",
        "qwerty",
        "qwertyuiop",
        "administrator",
        "letmein",
        "changeme",
        "welcome",
        "iloveyou",
        "memoriq",
    ):
        errors.append("Password is too common or predictable. Choose a more unique passphrase.")

    # Reject passwords containing user's email local-part or name tokens
    user_inputs: list[str] = []
    if email:
        local = email.split("@", 1)[0].strip().lower()
        if local:
            user_inputs.append(local)
            if len(local) >= 3 and local in lowered:
                errors.append("Password must not contain your email address.")
        user_inputs.append(email.lower())
    if name:
        for token in re.split(r"[\s._-]+", name.strip().lower()):
            if len(token) >= 3:
                user_inputs.append(token)
                if token in lowered:
                    errors.append("Password must not contain your name.")
                    break

    # Local offline entropy/predictability check via zxcvbn (never leaves server)
    # Cap analyzed input to 72 chars because zxcvbn runtime grows on huge strings
    if len(errors) == 0:
        analysis = zxcvbn(password[:72], user_inputs=user_inputs)
        if analysis["score"] < 3:
            errors.append(
                "Password is too predictable. Mix unrelated words, numbers, and symbols."
            )

    return errors
