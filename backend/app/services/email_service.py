"""Async-safe Gmail SMTP mailer using Python stdlib smtplib (SSL 465 / STARTTLS 587)."""

from __future__ import annotations

import asyncio
import html
import logging
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formataddr
from typing import Protocol

from app.core.config import Settings

logger = logging.getLogger(__name__)


class EmailSenderProtocol(Protocol):
    async def send_password_reset_email(
        self,
        *,
        to_email: str,
        recipient_name: str,
        reset_url: str,
        expires_minutes: int,
    ) -> bool: ...


def _build_reset_email_message(
    settings: Settings,
    *,
    to_email: str,
    recipient_name: str,
    reset_url: str,
    expires_minutes: int,
) -> EmailMessage:
    safe_name = recipient_name.strip() or "there"
    html_name = html.escape(safe_name)
    html_url = html.escape(reset_url, quote=True)

    msg = EmailMessage()
    msg["Subject"] = "Reset your Memoriq password"
    msg["From"] = formataddr((settings.smtp_from_name, settings.effective_smtp_from_email))
    msg["To"] = to_email

    text_body = (
        f"Hi {safe_name},\n\n"
        "We received a request to reset your Memoriq password.\n"
        f"Open the single-use link below within {expires_minutes} minutes to choose a new password:\n\n"
        f"{reset_url}\n\n"
        "If you did not request this reset, you can safely ignore this email—your password has not changed.\n"
    )
    html_body = f"""<!doctype html>
<html lang="en">
  <body style="margin:0;padding:24px;background:#f6f7fb;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;color:#0f172a;">
    <div style="max-width:520px;margin:0 auto;background:#ffffff;border:1px solid #e2e6f0;border-radius:16px;padding:32px;">
      <h1 style="margin:0 0 12px;font-size:20px;color:#0f172a;">Reset your Memoriq password</h1>
      <p style="margin:0 0 16px;font-size:14px;line-height:1.6;color:#475569;">
        Hi {html_name}, we received a request to reset the password for your Memoriq account.
      </p>
      <p style="margin:0 0 24px;font-size:14px;line-height:1.6;color:#475569;">
        Click the button below to choose a new password. This link can only be used <strong>once</strong> and expires in <strong>{expires_minutes} minutes</strong>.
      </p>
      <div style="margin:0 0 24px;">
        <a href="{html_url}" style="display:inline-block;padding:12px 24px;background:#4f46e5;color:#ffffff;text-decoration:none;font-weight:700;font-size:14px;border-radius:12px;">
          Reset Password
        </a>
      </div>
      <p style="margin:0 0 8px;font-size:12px;color:#64748b;">
        Or copy and paste this link into your browser:
      </p>
      <p style="margin:0 0 24px;font-size:12px;word-break:break-all;color:#4f46e5;">
        {html_url}
      </p>
      <hr style="border:none;border-top:1px solid #e2e6f0;margin:20px 0;" />
      <p style="margin:0;font-size:12px;line-height:1.5;color:#64748b;">
        Didn&apos;t request a password reset? You can safely ignore this email—your account remains secure.
      </p>
    </div>
  </body>
</html>"""

    msg.set_content(text_body)
    msg.add_alternative(html_body, subtype="html")
    return msg


def _send_smtp_sync(settings: Settings, message: EmailMessage) -> None:
    context = ssl.create_default_context()
    username = settings.smtp_username.strip()
    # Google displays 16-char App Passwords grouped in fours with spaces; strip spaces safely
    app_password = settings.smtp_app_password.replace(" ", "").strip()

    if settings.effective_smtp_use_ssl:
        with smtplib.SMTP_SSL(
            settings.smtp_host.strip(),
            settings.smtp_port,
            context=context,
            timeout=15,
        ) as server:
            server.login(username, app_password)
            server.send_message(message)
    else:
        with smtplib.SMTP(
            settings.smtp_host.strip(),
            settings.smtp_port,
            timeout=15,
        ) as server:
            server.ehlo()
            server.starttls(context=context)
            server.ehlo()
            server.login(username, app_password)
            server.send_message(message)


class SmtpEmailSender:
    """Production Gmail/SMTP sender executing blocking smtplib I/O inside a worker thread."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    async def send_password_reset_email(
        self,
        *,
        to_email: str,
        recipient_name: str,
        reset_url: str,
        expires_minutes: int,
    ) -> bool:
        if not self.settings.smtp_configured:
            logger.warning(
                "password_reset_email_skipped",
                extra={"reason": "smtp_not_configured"},
            )
            return False

        message = _build_reset_email_message(
            self.settings,
            to_email=to_email,
            recipient_name=recipient_name,
            reset_url=reset_url,
            expires_minutes=expires_minutes,
        )
        try:
            await asyncio.to_thread(_send_smtp_sync, self.settings, message)
            logger.info("password_reset_email_sent")
            return True
        except Exception:
            # Never log raw reset links or SMTP credentials
            logger.exception("password_reset_email_failed")
            return False
