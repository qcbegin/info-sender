from __future__ import annotations

import calendar
from datetime import datetime, timezone

import feedparser
import httpx

from ..config import FeedConfig
from ..models import Item, SourceReport

USER_AGENT = "Mozilla/5.0 (compatible; info-sender/0.1; +personal Kindle digest)"


def _entry_time(entry) -> datetime | None:
    for key in ("published_parsed", "updated_parsed", "created_parsed"):
        st = entry.get(key)
        if st:
            return datetime.fromtimestamp(calendar.timegm(st), tz=timezone.utc)
    return None


def _entry_html(entry) -> str:
    # Prefer full content over summary when the feed provides both.
    contents = entry.get("content") or []
    best = ""
    for c in contents:
        value = c.get("value") or ""
        if len(value) > len(best):
            best = value
    summary = entry.get("summary") or entry.get("description") or ""
    return best if len(best) >= len(summary) else summary


def fetch_feed(feed: FeedConfig, since: datetime, client: httpx.Client) -> tuple[list[Item], SourceReport]:
    report = SourceReport(name=feed.name)
    try:
        resp = client.get(feed.url, headers={"User-Agent": USER_AGENT}, timeout=60, follow_redirects=True)
        resp.raise_for_status()
    except httpx.HTTPStatusError as e:
        report.error = f"HTTP {e.response.status_code}"
        return [], report
    except httpx.HTTPError as e:
        report.error = f"{type(e).__name__}: {e}"[:200]
        return [], report

    parsed = feedparser.parse(resp.content)
    if parsed.bozo and not parsed.entries:
        report.error = f"无法解析 feed: {parsed.get('bozo_exception')}"[:200]
        return [], report

    items: list[Item] = []
    for entry in parsed.entries:
        published = _entry_time(entry)
        if published is None:
            # No date: keep it, de-duplication via state prevents re-sending.
            published = datetime.now(timezone.utc)
        if published <= since:
            continue
        link = entry.get("link")
        uid = Item.make_uid("rss", entry.get("id") or link or entry.get("title"))
        items.append(
            Item(
                source=feed.name,
                group=feed.group,
                title=(entry.get("title") or "(无标题)").strip(),
                link=link,
                published=published,
                html=_entry_html(entry),
                uid=uid,
                fulltext=feed.fulltext,
                author=entry.get("author"),
            )
        )
    items.sort(key=lambda i: i.published, reverse=True)
    if feed.max_items:
        items = items[: feed.max_items]
    report.fetched = len(items)
    return items, report
