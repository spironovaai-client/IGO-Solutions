"""Outbound email for contact-form notifications.

Backends (EMAIL_BACKEND):
* console  – development only: the message is logged and written to var/outbox/.
* smtp     – real delivery through the configured SMTP server.
* disabled – the form reports that online enquiries are unavailable.

Delivery errors are raised as EmailDeliveryError so the caller can tell the
visitor the truth instead of showing a false success message.
"""

from __future__ import annotations

import asyncio
import logging
import smtplib
import ssl
from datetime import UTC, datetime
from email.message import EmailMessage
from email.utils import formataddr, make_msgid
from pathlib import Path

from app.config import PROJECT_DIR, Settings
from app.schemas.contact import ContactSubmission

log = logging.getLogger("igo.email")
OUTBOX = PROJECT_DIR / "var" / "outbox"


class EmailDeliveryError(RuntimeError):
    pass


class EmailUnavailableError(RuntimeError):
    pass


def build_message(sub: ContactSubmission, settings: Settings) -> EmailMessage:
    msg = EmailMessage()
    msg["Subject"] = f"[Website enquiry] {sub.subject_label}" + (
        f" – {sub.interest_label}" if sub.interest_label else ""
    )
    msg["From"] = settings.mail_from
    msg["To"] = settings.mail_to
    # Header values are validated single-line strings; EmailMessage also refuses CR/LF.
    msg["Reply-To"] = formataddr((sub.full_name, str(sub.email)))
    msg["Message-ID"] = make_msgid(domain="igosolutions.eu")
    lines = [
        "A new enquiry was submitted through the website contact form.",
        "",
        f"Name:      {sub.full_name}",
        f"Email:     {sub.email}",
        f"Phone:     {sub.phone or '—'}",
        f"Company:   {sub.company}",
        f"Subject:   {sub.subject_label}",
        f"Interest:  {sub.interest_label or '—'}",
        f"Consent:   privacy notice accepted at {datetime.now(UTC):%Y-%m-%d %H:%M UTC}",
        "",
        "Message:",
        sub.message,
        "",
        "—",
        "Sent by the IGO Solutions website. Reply directly to respond to the sender.",
    ]
    msg.set_content("\n".join(lines))
    return msg


class EmailService:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    @property
    def available(self) -> bool:
        s = self.settings
        if s.email_backend == "disabled":
            return False
        if s.email_backend == "smtp":
            return bool(s.smtp_host and s.mail_to)
        return True

    @property
    def is_development_backend(self) -> bool:
        return self.settings.email_backend == "console"

    async def send_contact(self, sub: ContactSubmission) -> None:
        if not self.available:
            raise EmailUnavailableError("email backend is not configured")
        msg = build_message(sub, self.settings)
        if self.settings.email_backend == "console":
            await asyncio.to_thread(self._write_outbox, msg)
            return
        try:
            await asyncio.to_thread(self._send_smtp, msg)
        except (smtplib.SMTPException, OSError, ssl.SSLError) as exc:
            log.error("contact email delivery failed: %s", exc.__class__.__name__)
            raise EmailDeliveryError("delivery failed") from exc

    # -- backends -----------------------------------------------------------------
    def _write_outbox(self, msg: EmailMessage) -> Path:
        OUTBOX.mkdir(parents=True, exist_ok=True)
        path = OUTBOX / f"{datetime.now(UTC):%Y%m%dT%H%M%S%f}.eml"
        path.write_bytes(bytes(msg))
        log.info("[console email backend] message written to %s (not delivered)", path)
        return path

    def _send_smtp(self, msg: EmailMessage) -> None:
        s = self.settings
        context = ssl.create_default_context()
        if s.smtp_security == "ssl":
            server: smtplib.SMTP = smtplib.SMTP_SSL(
                s.smtp_host, s.smtp_port, timeout=s.smtp_timeout_seconds, context=context
            )
        else:
            server = smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=s.smtp_timeout_seconds)
        with server:
            if s.smtp_security == "starttls":
                server.starttls(context=context)
            if s.smtp_username:
                server.login(s.smtp_username, s.smtp_password.get_secret_value())
            server.send_message(msg)
