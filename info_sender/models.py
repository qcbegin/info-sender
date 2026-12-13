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
    daily_merge: bool = False  # merge with same-source posts of the same day
    kind: str = "rss"  # newsletter / rss / wechat / social: decides priority under the per-issue cap
    # Filled by the pipeline
    clean_html: str = ""
    # Gmail bookkeeping (IMAP UID inside the label folder)
    imap_uid: bytes | None = None
    # A merged daily entry (social media): the individual posts, newest first
    posts: list["Item"] = field(default_factory=list)

    def all_uids(self) -> list[str]:
        return [p.uid for p in self.posts] if self.posts else [self.uid]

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
