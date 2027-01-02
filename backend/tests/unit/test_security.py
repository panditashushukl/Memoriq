from __future__ import annotations

from datetime import timedelta

import bcrypt
import jwt
import pytest

from app.core.logging import REDACTED, redact_data, scrub_text
from app.core.password_policy import validate_password_strength
from app.core.security import (
    create_jwt_token,
    decode_jwt_token,
    dummy_verify_password,
    hash_password,
    hash_token,
    verify_password,
    verify_password_and_update,
)


def test_argon2id_hashing_pepper_and_verification() -> None:
    pw = "Violet!Cedar#8429Leaf"
    pepper = "server-pepper-key-123"
    hashed = hash_password(pw, pepper)
    assert hashed.startswith("$argon2id$")
    assert hashed != pw
    assert verify_password(pw, hashed, pepper) is True
    assert verify_password("WrongPass!99999", hashed, pepper) is False
    # Different pepper must fail verification
    assert verify_password(pw, hashed, "different-pepper") is False
    # Dummy verify must not raise
    dummy_verify_password(pw, pepper)


def test_legacy_bcrypt_upgrades_transparently_to_argon2id() -> None:
    pw = "Amber!Mountain#7712"
    bcrypt_hash = bcrypt.hashpw(pw.encode("utf-8"), bcrypt.gensalt(rounds=4)).decode("utf-8")
    ok, upgraded = verify_password_and_update(pw, bcrypt_hash, pepper="my-pepper")
    assert ok is True
    assert upgraded is not None
    assert upgraded.startswith("$argon2id$")
    assert verify_password(pw, upgraded, pepper="my-pepper") is True


def test_strong_password_policy_rules() -> None:
    assert validate_password_strength("Cobalt!River#9281Desk", name="Alice", email="alice@example.com") == []
    assert validate_password_strength("Short1!")  # < 12 chars
    assert validate_password_strength("alllowercase1234!")  # no uppercase
    assert validate_password_strength("ALLUPPERCASE1234!")  # no lowercase
    assert validate_password_strength("NoDigitsAllowed!!")  # no digit
    assert validate_password_strength("NoSymbolsHere1234")  # no symbol
    assert validate_password_strength("Password123!")  # common
    assert validate_password_strength("Alice!Secret#9821", name="Alice", email="a@example.com")  # contains name
    assert validate_password_strength("MyEmail99!Jsmith#", name="Bob", email="jsmith@example.com")  # contains email


def test_jwt_create_decode_version_and_type_isolation(test_settings) -> None:
    access, _ = create_jwt_token("user-1", "access", test_settings, token_version=3)
    refresh, _ = create_jwt_token("user-1", "refresh", test_settings, token_version=3)

    payload = decode_jwt_token(access, test_settings, expected_type="access")
    assert payload["sub"] == "user-1"
    assert payload["tv"] == 3

    with pytest.raises(jwt.InvalidTokenError):
        decode_jwt_token(access, test_settings, expected_type="refresh")
    with pytest.raises(jwt.InvalidTokenError):
        decode_jwt_token(refresh, test_settings, expected_type="access")


def test_jwt_expired_token_rejected(test_settings) -> None:
    expired, _ = create_jwt_token(
        "user-1", "access", test_settings, expires_delta=timedelta(seconds=-5)
    )
    with pytest.raises(jwt.ExpiredSignatureError):
        decode_jwt_token(expired, test_settings, expected_type="access")


def test_structured_log_redaction() -> None:
    raw = {
        "user_id": "u123",
        "password": "SuperSecretPassword!99",
        "confirm_password": "SuperSecretPassword!99",
        "current_password": "OldPassword!88",
        "new_password": "NewPassword!77",
        "authorization": "Bearer eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxIn0.sig",
        "nested": {"cookie": "memoriq_refresh_token=abc", "gemini_api_key": "AIzaSyFakeKey123456789012345"},
    }
    clean = redact_data(raw)
    assert clean["user_id"] == "u123"
    assert clean["password"] == REDACTED
    assert clean["confirm_password"] == REDACTED
    assert clean["current_password"] == REDACTED
    assert clean["new_password"] == REDACTED
    assert clean["authorization"] == REDACTED
    assert clean["nested"]["cookie"] == REDACTED
    assert clean["nested"]["gemini_api_key"] == REDACTED

    scrubbed = scrub_text("password=MySecret!123 Bearer abc.def.ghi $argon2id$v=19$m=19456$hash AIzaSyFakeKey123456789012345")
    assert "MySecret!123" not in scrubbed
    assert "$argon2id$" not in scrubbed
    assert "AIzaSy" not in scrubbed


def test_hash_token_is_deterministic() -> None:
    assert hash_token("abc") == hash_token("abc")
    assert hash_token("abc") != hash_token("abd")


def test_gmail_smtp_reset_email_builder_and_config(test_settings) -> None:
    from app.services.email_service import _build_reset_email_message

    cfg_empty = test_settings.model_copy(update={"smtp_username": "", "smtp_app_password": ""})
    assert cfg_empty.smtp_configured is False

    cfg_ssl = test_settings.model_copy(
        update={
            "smtp_host": "smtp.gmail.com",
            "smtp_port": 465,
            "smtp_use_ssl": None,
            "smtp_username": "sender@gmail.com",
            "smtp_app_password": "abcd efgh ijkl mnop",
        }
    )
    assert cfg_ssl.smtp_configured is True
    assert cfg_ssl.effective_smtp_use_ssl is True

    cfg_tls = cfg_ssl.model_copy(update={"smtp_port": 587})
    assert cfg_tls.effective_smtp_use_ssl is False

    msg = _build_reset_email_message(
        cfg_ssl,
        to_email="user@gmail.com",
        recipient_name="<script>Alice</script>",
        reset_url="https://memoriq.app/reset-password?token=abc123",
        expires_minutes=30,
    )
    assert msg["To"] == "user@gmail.com"
    html_part = msg.get_body(preferencelist=("html",)).get_content()
    assert "https://memoriq.app/reset-password?token=abc123" in html_part
    assert "<script>" not in html_part  # properly HTML-escaped!
