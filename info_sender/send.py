from __future__ import annotations

import smtplib
from email.message import EmailMessage
from pathlib import Path

SMTP_HOST = "smtp.gmail.com"
SMTP_PORT = 465
MAX_ATTACHMENT_BYTES = 45 * 1024 * 1024  # Send to Kindle email limit is ~50 MB


def send_to_kindle(epub_path: Path, subject: str, sender: str, app_password: str, kindle_email: str) -> None:
    data = epub_path.read_bytes()
    if len(data) > MAX_ATTACHMENT_BYTES:
        raise RuntimeError(f"EPUB is {len(data) / 1e6:.1f} MB, over the 45 MB limit")
    msg = EmailMessage()
    msg["From"] = sender
    msg["To"] = kindle_email
    msg["Subject"] = subject
    msg.set_content("Daily digest from info-sender.")
    msg.add_attachment(data, maintype="application", subtype="epub+zip", filename=epub_path.name)
    with smtplib.SMTP_SSL(SMTP_HOST, SMTP_PORT, timeout=120) as smtp:
        smtp.login(sender, app_password)
        smtp.send_message(msg)
