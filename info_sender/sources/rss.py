from __future__ import annotations

import calendar
import html
import logging
import re
import time
from datetime import datetime, timezone

import feedparser
import httpx

from ..config import FeedConfig
from ..models import Item, SourceReport

USER_AGENT = "Mozilla/5.0 (compatible; info-sender/0.1; +personal Kindle digest)"
log = logging.getLogger("info_sender")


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


RETRY_DELAYS = (10, 30, 60)  # seconds before the 2nd, 3rd and 4th attempt
RETRY_STATUS = {429, 500, 502, 503, 504}
# RSSHub answers a missing route config (e.g. no Twitter token) or a site refusing
# anonymous access with 503 too; retrying cannot fix those, so fail fast.
NO_RETRY_MARKERS = ("ConfigNotFoundError", "not configured", "as a logged-out visitor")


def _rsshub_error(resp: httpx.Response) -> str | None:
    """Pull the message out of RSSHub's error page ("Error Message: <code>…</code>")."""
    text = resp.text[:20000]
    m = re.search(r"Error Message:.*?<code[^>]*>(.*?)</code>", text, re.S | re.I)
    if not m:
        m = re.search(r'"message"\s*:\s*"([^"]+)"', text)  # format=json
    if not m:
        return None
    msg = html.unescape(re.sub(r"<[^>]+>", "", m.group(1)))
    return " ".join(msg.split())[:200] or None


def _get_with_retry(url: str, client: httpx.Client, report: SourceReport) -> httpx.Response | None:
    """GET with backoff on transient failures (5xx, 429, timeouts, connection errors)."""
    attempts = len(RETRY_DELAYS) + 1
    for attempt in range(1, attempts + 1):
        try:
            resp = client.get(url, headers={"User-Agent": USER_AGENT}, timeout=60, follow_redirects=True)
            resp.raise_for_status()
            if attempt > 1:
                report.notes.append(f"第 {attempt} 次尝试成功")
            return resp
        except httpx.HTTPStatusError as e:
            code = e.response.status_code
            detail = _rsshub_error(e.response)
            report.error = f"HTTP {code}: {detail}" if detail else f"HTTP {code}"
            if code not in RETRY_STATUS:
                return None
            if detail and any(m in detail for m in NO_RETRY_MARKERS):
                return None
        except httpx.HTTPError as e:
            report.error = f"{type(e).__name__}: {e}"[:200]
        if attempt < attempts:
            delay = RETRY_DELAYS[attempt - 1]
            log.info("%s: %s, retrying in %ss (%d/%d)", report.name, report.error, delay, attempt, attempts - 1)
            time.sleep(delay)
    report.error = f"{report.error}（重试 {attempts - 1} 次后仍失败）"
    return None


def fetch_feed(feed: FeedConfig, since: datetime, client: httpx.Client) -> tuple[list[Item], SourceReport]:
    report = SourceReport(name=feed.name)
    resp = _get_with_retry(feed.url, client, report)
    if resp is None:
        return [], report
    report.error = None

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
                daily_merge=feed.daily_merge,
                kind=feed.kind,
            )
        )
    items.sort(key=lambda i: i.published, reverse=True)
    if feed.max_items:
        items = items[: feed.max_items]
    report.fetched = len(items)
    return items, report
