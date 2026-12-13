"""Read newsletters from a Gmail label over IMAP (app password), then label + archive them."""

from __future__ import annotations

import email
import imaplib
import re
from datetime import datetime, timedelta, timezone
from email.header import decode_header, make_header
from email.message import Message
from email.utils import parseaddr, parsedate_to_datetime

from ..config import GmailConfig
from ..models import Item, SourceReport

IMAP_HOST = "imap.gmail.com"


def _quote(mailbox: str) -> str:
    return '"' + mailbox.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _decode(value: str | None) -> str:
    if not value:
        return ""
    try:
        return str(make_header(decode_header(value)))
    except Exception:
        return value


def _html_body(msg: Message) -> str:
    html, text = None, None
    for part in msg.walk():
        if part.get_content_maintype() == "multipart" or part.get_filename():
            continue
        ctype = part.get_content_type()
        payload = part.get_payload(decode=True)
        if payload is None:
            continue
        charset = part.get_content_charset() or "utf-8"
        try:
            decoded = payload.decode(charset, errors="replace")
        except LookupError:
            decoded = payload.decode("utf-8", errors="replace")
        if ctype == "text/html" and html is None:
            html = decoded
        elif ctype == "text/plain" and text is None:
            text = decoded
    if html:
        return html
    if text:
        from html import escape

        paras = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
        return "".join(f"<p>{escape(p).replace(chr(10), '<br/>')}</p>" for p in paras)
    return ""


class GmailSource:
    def __init__(self, cfg: GmailConfig, address: str, app_password: str):
        self.cfg = cfg
        self.address = address
        self.app_password = app_password
        self.conn: imaplib.IMAP4_SSL | None = None

    def __enter__(self):
        self.conn = imaplib.IMAP4_SSL(IMAP_HOST)
        self.conn.login(self.address, self.app_password)
        return self

    def __exit__(self, *exc):
        if self.conn is not None:
            try:
                self.conn.logout()
            except Exception:
                pass

    def fetch(self, since: datetime) -> tuple[list[Item], SourceReport]:
        report = SourceReport(name=f"Gmail 标签 {self.cfg.label}")
        assert self.conn is not None
        typ, _ = self.conn.select(_quote(self.cfg.label))
        if typ != "OK":
            report.error = f"找不到 Gmail 标签 {self.cfg.label}"
            return [], report

        # IMAP SINCE is date-granular; look back one extra day and rely on the done label.
        since_date = (since - timedelta(days=1)).strftime("%d-%b-%Y")
        typ, data = self.conn.uid("SEARCH", None, "SINCE", since_date)
        if typ != "OK":
            report.error = "IMAP 搜索失败"
            return [], report
        uids = data[0].split() if data and data[0] else []

        items: list[Item] = []
        for uid in uids:
            typ, parts = self.conn.uid("FETCH", uid, "(X-GM-LABELS BODY.PEEK[])")
            if typ != "OK" or not parts or parts[0] is None:
                continue
            meta, raw = parts[0][0].decode("utf-8", "replace"), parts[0][1]
            labels = meta.split("X-GM-LABELS (", 1)[-1]
            if self.cfg.done_label in labels:
                continue
            msg = email.message_from_bytes(raw)
            try:
                published = parsedate_to_datetime(msg.get("Date"))
                if published.tzinfo is None:
                    published = published.replace(tzinfo=timezone.utc)
            except Exception:
                published = datetime.now(timezone.utc)
            sender_name, sender_addr = parseaddr(_decode(msg.get("From")))
            sender = sender_name or sender_addr or "Newsletter"
            message_id = msg.get("Message-ID") or f"{sender_addr}-{msg.get('Date')}"
            items.append(
                Item(
                    source=sender,
                    group="Newsletter",
                    title=_decode(msg.get("Subject")) or "(无主题)",
                    link=None,
                    published=published,
                    html=_html_body(msg),
                    uid=Item.make_uid("mail", message_id),
                    author=sender,
                    imap_uid=uid,
                    kind="newsletter",
                )
            )
        report.fetched = len(items)
        return items, report

    def mark_done(self, items: list[Item]) -> None:
        """Add the done label and (optionally) archive, i.e. remove from Inbox."""
        assert self.conn is not None
        uids = [i.imap_uid for i in items if i.imap_uid]
        if not uids:
            return
        uid_set = b",".join(uids).decode()
        self.conn.uid("STORE", uid_set, "+X-GM-LABELS", f"({_quote(self.cfg.done_label)})")
        if self.cfg.archive:
            self.conn.uid("STORE", uid_set, "-X-GM-LABELS", "(\\Inbox)")
