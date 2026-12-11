"""RSS 2.0 output."""
from __future__ import annotations

from datetime import datetime, timezone
from email.utils import format_datetime
from html import escape

from . import db, filters
from .config import settings

# An article enters the feed once its body is fetched, or once we gave up on the
# body (then digest + link), or after this long — so a reader that deduplicates
# by link never gets a digest-only copy first and the full text never.
READY_AFTER = 24 * 3600


def _rfc822(ts: int) -> str:
    return format_datetime(datetime.fromtimestamp(ts, tz=timezone.utc))


def _cdata(s: str) -> str:
    return "<![CDATA[" + s.replace("]]>", "]]]]><![CDATA[>") + "]]>"


def items(account_id: str | None = None, limit: int | None = None) -> list:
    limit = limit or settings.feed_size
    ready = f"(a.content_state IN (1, 2) OR a.created_at < ?) AND {filters.VISIBLE_SQL}"
    args: list = [db.now() - READY_AFTER]
    where = ready
    if account_id:
        where += " AND a.account_id = ?"
        args.append(account_id)
    return db.q(
        f"""SELECT a.*, c.name AS account FROM articles a LEFT JOIN accounts c ON c.id = a.account_id
            WHERE {where} ORDER BY a.published DESC LIMIT ?""",
        (*args, limit),
    )


def render(title: str, self_url: str, rows: list) -> str:
    out = [
        '<?xml version="1.0" encoding="utf-8"?>',
        '<rss version="2.0" xmlns:content="http://purl.org/rss/1.0/modules/content/" '
        'xmlns:dc="http://purl.org/dc/elements/1.1/">',
        "<channel>",
        f"<title>{escape(title)}</title>",
        f"<link>{escape(self_url)}</link>",
        f"<description>{escape(title)}</description>",
        "<language>zh-CN</language>",
        f"<lastBuildDate>{_rfc822(db.now())}</lastBuildDate>",
    ]
    for r in rows:
        body = r["content_html"] if r["content_state"] == 1 and r["content_html"] else ""
        if not body:
            parts = []
            if r["cover"]:
                parts.append(f'<p><img src="{escape(r["cover"])}"/></p>')
            if r["digest"]:
                parts.append(f"<p>{escape(r['digest'])}</p>")
            parts.append(f'<p><a href="{escape(r["link"])}">阅读原文</a></p>')
            body = "".join(parts)
        author = r["author"] or r["account"] or ""
        out += [
            "<item>",
            f"<title>{escape(r['title'])}</title>",
            f"<link>{escape(r['link'])}</link>",
            f'<guid isPermaLink="true">{escape(r["link"])}</guid>',
            f"<pubDate>{_rfc822(r['published'])}</pubDate>",
            f"<dc:creator>{escape(author)}</dc:creator>" if author else "",
            f"<description>{escape(r['digest'] or '')}</description>",
            f"<content:encoded>{_cdata(body)}</content:encoded>",
            "</item>",
        ]
    out += ["</channel>", "</rss>"]
    return "\n".join(x for x in out if x)
