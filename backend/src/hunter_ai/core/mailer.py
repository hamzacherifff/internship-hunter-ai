"""Transactional e-mail: account confirmation and password reset, over SMTP.

Any SMTP provider works (Resend, Brevo, Postmark, Amazon SES, a university server...):
see docs/DEPLOYMENT.md. Messages are sent after the HTTP response (FastAPI background
task), so a slow mail server never slows down sign-up. A failure is logged without the
recipient's address or the link, and never reaches the user's request.

Only two kinds of message exist, both triggered by the user themself; nothing else is
ever sent (no newsletter, no tracking pixel, no link tracking).
"""

from __future__ import annotations

import html
import logging
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import make_msgid

from hunter_ai.core.settings import Settings, get_settings

log = logging.getLogger(__name__)

PRODUCT = "Internship Hunter"

# Inline styles only: many mail clients ignore <style> blocks.
_FONT = "-apple-system,Segoe UI,Roboto,Helvetica,Arial,sans-serif"
_BUTTON = (
    "display:inline-block;background:#4f46e5;color:#ffffff;text-decoration:none;"
    "font-weight:600;font-size:14px;padding:12px 20px;border-radius:8px"
)
_CARD = (
    "max-width:480px;background:#ffffff;border:1px solid #e4e4e7;border-radius:12px;padding:32px"
)
_TABLE = 'role="presentation" width="100%" cellpadding="0" cellspacing="0"'
_HTML = (
    '<!doctype html><html><body style="margin:0;background:#f4f4f5;'
    f'font-family:{_FONT};color:#18181b">'
    f'<table {_TABLE} style="padding:32px 12px"><tr><td align="center">'
    f'<table {_TABLE} style="{_CARD}">'
    '<tr><td style="font-size:15px;font-weight:600;padding-bottom:24px">{product}</td></tr>'
    '<tr><td style="font-size:15px;line-height:1.6;padding-bottom:24px">{intro}</td></tr>'
    f'<tr><td style="padding-bottom:24px"><a href="{{url}}" style="{_BUTTON}">'
    "{action}</a></td></tr>"
    '<tr><td style="font-size:13px;line-height:1.6;color:#52525b;padding-bottom:16px">'
    "{outro}</td></tr>"
    '<tr><td style="font-size:12px;line-height:1.6;color:#71717a;word-break:break-all">'
    "If the button does not work, copy this address into your browser:<br>{url}</td></tr>"
    "</table></td></tr></table></body></html>"
)


def _message(to: str, subject: str, intro: str, action: str, url: str, outro: str) -> EmailMessage:
    settings = get_settings()
    msg = EmailMessage()
    msg["From"] = settings.mail_from
    msg["To"] = to
    msg["Subject"] = subject
    msg["Message-ID"] = make_msgid(domain=settings.mail_from.rsplit("@", 1)[-1].strip("> "))
    msg.set_content(f"{intro}\n\n{action}:\n{url}\n\n{outro}\n\n{PRODUCT}\n")
    e = html.escape
    msg.add_alternative(
        _HTML.format(
            product=e(PRODUCT), intro=e(intro), action=e(action), url=e(url), outro=e(outro)
        ),
        subtype="html",
    )
    return msg


def verification_message(to: str, name: str, url: str) -> EmailMessage:
    hello = f"Hi {name}," if name else "Hi,"
    return _message(
        to,
        f"Confirm your e-mail for {PRODUCT}",
        f"{hello} welcome to {PRODUCT}. Please confirm that this address is yours.",
        "Confirm my e-mail",
        url,
        "The link is valid for 48 hours. If you did not create an account, ignore this"
        " message: nothing will happen.",
    )


def reset_message(to: str, url: str) -> EmailMessage:
    return _message(
        to,
        f"Reset your {PRODUCT} password",
        "Someone (hopefully you) asked to reset the password of this account.",
        "Choose a new password",
        url,
        "The link is valid for 1 hour and works once. If you did not ask for it, ignore this"
        " message: your password stays the same.",
    )


def deliver(msg: EmailMessage, settings: Settings | None = None) -> None:
    """Sends one message. Tests replace this function."""
    s = settings or get_settings()
    context = ssl.create_default_context()
    server: smtplib.SMTP
    if s.smtp_security == "ssl":
        server = smtplib.SMTP_SSL(s.smtp_host, s.smtp_port, timeout=20, context=context)
    else:
        server = smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=20)
    with server:
        if s.smtp_security == "starttls":
            server.starttls(context=context)
        if s.smtp_username:
            server.login(s.smtp_username, s.smtp_password)
        server.send_message(msg)


def send(msg: EmailMessage) -> None:
    """Background-task entry point: never raises, never logs the address or the link."""
    try:
        deliver(msg)
    except Exception as exc:  # noqa: BLE001 - a mail failure must not crash the worker
        log.warning("e-mail not sent (%s): %s", msg["Subject"], type(exc).__name__)
