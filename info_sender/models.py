from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from datetime import datetime


@dataclass
class Item:
    """One article or newsletter issue going into the digest."""

    source: str  # display name of the feed / "Newsletter: <sender>"
    group: str  # section in the table of contents
    title: str
    link: str | None
    published: datetime  # timezone-aware
    html: str  # raw HTML body as received
    uid: str  # stable id used for de-duplication
    fulltext: bool = False
    author: str | None = None
    # Filled by the pipeline
    clean_html: str = ""
    # Gmail bookkeeping (IMAP UID inside the label folder)
    imap_uid: bytes | None = None

    @staticmethod
    def make_uid(*parts: str | None) -> str:
        raw = "\x1f".join(p or "" for p in parts)
        return hashlib.sha1(raw.encode("utf-8")).hexdigest()


@dataclass
class SourceReport:
    name: str
    fetched: int = 0
    included: int = 0
    error: str | None = None
    notes: list[str] = field(default_factory=list)
