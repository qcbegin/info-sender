"""Email alerts (login expired, repeated rate limiting)."""
from __future__ import annotations

import logging
import smtplib
import ssl
from email.message import EmailMessage

from . import db
from .config import settings

log = logging.getLogger("wxrss")

MIN_GAP = 20 * 3600  # don't repeat the same kind of alert more often than this


def configured() -> bool:
    return bool(settings.smtp_user and settings.smtp_password and settings.notify_to)


def send(kind: str, subject: str, body: str, force: bool = False) -> bool:
    """Send one email; the same `kind` at most once per MIN_GAP unless forced."""
    if not configured():
        log.warning("email not configured, alert dropped: %s", subject)
        return False
    key = f"alert_sent:{kind}"
    last = db.get(key, 0)
    if not force and db.now() - last < MIN_GAP:
        return False
    msg = EmailMessage()
    msg["Subject"] = f"[wxrss] {subject}"
    msg["From"] = settings.smtp_user
    msg["To"] = settings.notify_to
    msg.set_content(body)
    try:
        with smtplib.SMTP_SSL(settings.smtp_host, settings.smtp_port, context=ssl.create_default_context(), timeout=30) as s:
            s.login(settings.smtp_user, settings.smtp_password)
            s.send_message(msg)
    except Exception as e:  # noqa: BLE001 - an alert must never break a run
        log.error("email failed: %s", e)
        return False
    db.put(key, db.now())
    log.info("alert sent: %s", subject)
    return True


def clear(kind: str) -> None:
    db.put(f"alert_sent:{kind}", 0)
