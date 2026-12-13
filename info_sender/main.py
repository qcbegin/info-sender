from __future__ import annotations

import argparse
import logging
import shutil
import subprocess
import sys
from html import escape
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx

from .clean import IMG_MIN_SHORT_SIDE, ImageStore, clean_html, clean_title, text_length
from .config import load_config
from .epub import build_epub
from .extract import FULLTEXT_MIN_CHARS, fetch_fulltext
from .models import Item, SourceReport
from .send import send_to_kindle
from .social import drop_duplicate_posts, format_x_post, is_x_post, shorten_links
from .sources.gmail import GmailSource
from .sources.rss import fetch_feed
from .state import State

log = logging.getLogger("info_sender")

# Re-read this much before the previous run so late-published items are not missed;
# the "seen" list in the state file prevents duplicates.
OVERLAP = timedelta(hours=12)
# How far back a source that has been failing may catch up once it works again.
MAX_CATCH_UP = timedelta(days=7)


def epubcheck(path: Path) -> None:
    exe = shutil.which("epubcheck")
    if not exe:
        log.info("epubcheck not installed, skipping validation")
        return
    res = subprocess.run([exe, "--quiet", str(path)], capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError("epubcheck failed:\n" + (res.stdout + res.stderr)[-3000:])


def merge_daily(items: list[Item], tz) -> list[Item]:
    """Merge each social-media source's posts into one entry per local day."""
    out: list[Item] = []
    buckets: dict[tuple[str, str], list[Item]] = {}
    for item in items:
        if not item.daily_merge:
            out.append(item)
            continue
        day = item.published.astimezone(tz).strftime("%Y-%m-%d")
        buckets.setdefault((item.source, day), []).append(item)
    for (source, day), posts in buckets.items():
        posts.sort(key=lambda i: i.published, reverse=True)
        d = posts[0].published.astimezone(tz)
        out.append(
            Item(
                source=source,
                group=posts[0].group,
                title=f"{source} · {d.month}月{d.day}日",
                link=None,
                published=posts[0].published,
                html="",
                uid=Item.make_uid("daily", source, day),
                posts=posts,
                kind=posts[0].kind,
            )
        )
    return out


def select_items(items: list[Item], max_items: int, priority: list[str]) -> tuple[list[Item], list[Item]]:
    """Fill the issue by kind priority, newest first within a kind.

    Articles take one slot each; a social-media source takes one slot for all its posts
    (all its day entries in this issue).
    """
    rank = {k: n for n, k in enumerate(priority)}

    def prio(item: Item) -> int:
        return rank.get(item.kind, len(rank))

    units: dict[tuple, list[Item]] = {}
    for item in items:
        key = ("social", item.source) if item.posts else ("item", item.uid)
        units.setdefault(key, []).append(item)
    ordered = sorted(units.values(), key=lambda u: (prio(u[0]), -max(i.published.timestamp() for i in u)))
    included = [i for u in ordered[:max_items] for i in u]
    dropped = [i for u in ordered[max_items:] for i in u]
    included.sort(key=lambda i: (prio(i), -i.published.timestamp()))
    return included, dropped


def _render_posts(posts: list[Item], images: ImageStore, tz) -> str:
    """Feed-style body: time + link, the post itself, posts separated by rules. No titles."""
    parts = []
    for post in posts:
        meta = post.published.astimezone(tz).strftime("%H:%M")
        if post.link:
            meta += f' · <a href="{escape(post.link, quote=True)}">原文</a>'
        raw = format_x_post(post.html, post.link) if is_x_post(post) else post.html
        body = clean_html(raw, post.link, images, referer=post.link)
        body = shorten_links(body) if body else f"<p>{escape(clean_title(post.title))}</p>"
        parts.append(f'<div class="meta">{meta}</div>{body}')
    return '<hr class="post-sep"/>'.join(parts)


def run(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Build the daily Kindle digest and send it.")
    ap.add_argument("--config", default="feeds.yaml")
    ap.add_argument("--state", default="state/state.json")
    ap.add_argument("--out", default="out")
    ap.add_argument("--dry-run", action="store_true", help="build the EPUB only: no email, no labels, no state update")
    ap.add_argument("--no-gmail", action="store_true", help="skip the Gmail source")
    ap.add_argument("--since-hours", type=float, help="ignore state and include items from the last N hours")
    args = ap.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("trafilatura").setLevel(logging.ERROR)
    cfg = load_config(args.config)
    tz = ZoneInfo(cfg.timezone)
    state = State(args.state)
    now = datetime.now(timezone.utc)

    if args.since_hours is not None:
        since = now - timedelta(hours=args.since_hours)
    elif state.last_run:
        since = state.last_run - OVERLAP
    else:
        since = now - timedelta(hours=cfg.default_window_hours)
    log.info("collecting items published after %s", since.isoformat())

    def source_since(key: str) -> datetime:
        """A source that failed on earlier runs looks back to its last success (capped)."""
        if args.since_hours is not None or not state.last_run:
            return since
        ok = state.source_ok.get(key)
        if ok is None:  # new source, or never succeeded: backfill up to MAX_CATCH_UP
            return min(since, now - MAX_CATCH_UP)
        if ok >= state.last_run:
            return since
        return max(min(since, ok - OVERLAP), now - MAX_CATCH_UP)

    reports: list[SourceReport] = []
    candidates: list[Item] = []
    gmail: GmailSource | None = None

    with httpx.Client(http2=False) as client:
        for feed in cfg.feeds:
            feed_since = source_since(feed.name)
            if feed_since < since:
                log.info("%s: catching up from %s", feed.name, feed_since.isoformat())
            items, report = fetch_feed(feed, feed_since, client)
            log.info("%s: %s", feed.name, report.error or f"{report.fetched} new")
            if not report.error:
                state.source_ok[feed.name] = now
            reports.append(report)
            candidates.extend(items)

        use_gmail = cfg.gmail.enabled and not args.no_gmail
        if use_gmail and not (cfg.gmail_address and cfg.gmail_app_password):
            log.warning("GMAIL_ADDRESS / GMAIL_APP_PASSWORD not set, skipping Gmail")
            use_gmail = False
        if use_gmail:
            try:
                gmail = GmailSource(cfg.gmail, cfg.gmail_address, cfg.gmail_app_password).__enter__()
                items, report = gmail.fetch(source_since("gmail"))
            except Exception as e:  # login failure etc.
                items, report = [], SourceReport(name=f"Gmail 标签 {cfg.gmail.label}", error=f"{type(e).__name__}: {e}"[:200])
                gmail = None
            log.info("gmail: %s", report.error or f"{report.fetched} new")
            if not report.error:
                state.source_ok["gmail"] = now
            reports.append(report)
            candidates.extend(items)

        # De-duplicate against history and within this run
        fresh: list[Item] = []
        seen_now: set[str] = set()
        for item in candidates:
            if state.is_seen(item.uid) or item.uid in seen_now:
                continue
            seen_now.add(item.uid)
            fresh.append(item)

        # The same post reposted by several followed accounts appears once
        fresh, dupes = drop_duplicate_posts(fresh)
        if dupes:
            log.info("%d duplicate social posts dropped", len(dupes))
            by_src = {r.name: r for r in reports}
            for d in dupes:
                if d.source in by_src:
                    by_src[d.source].notes.append("1 条与其他账号重复，只保留一份")
        fresh = merge_daily(fresh, tz)
        included, dropped = select_items(fresh, cfg.max_items, cfg.priority)

        by_name = {r.name: r for r in reports}
        for item in included:
            r = by_name.get(item.source) or by_name.get(f"Gmail 标签 {cfg.gmail.label}")
            if r:
                r.included += len(item.posts) or 1

        if not included:
            log.info("nothing new, no digest today")
            if not args.dry_run:
                state.save(now)
            if gmail:
                gmail.__exit__(None, None, None)
            return 1 if reports and all(r.error for r in reports) else 0

        images = ImageStore(client)
        for item in included:
            if item.posts:
                item.clean_html = _render_posts(item.posts, images, tz)
                continue
            html = item.html
            if item.fulltext and item.link and text_length(html) < FULLTEXT_MIN_CHARS:
                full = fetch_fulltext(item.link, client)
                if full and text_length(full) > text_length(html):
                    html = full
            item.clean_html = clean_html(html, item.link, images, referer=item.link)
            item.title = clean_title(item.title)
        if images.failures:
            log.info("%d images could not be downloaded and were dropped", images.failures)
        if images.too_small:
            log.info("%d icons/logos/badges under %dpx dropped", images.too_small, IMG_MIN_SHORT_SIDE)

    date_str = now.astimezone(tz).strftime("%Y-%m-%d")
    out_path = Path(args.out) / f"daily-digest-{date_str}.epub"
    build_epub(included, list(images.images.values()), reports, dropped, cfg.title, now, tz, out_path)
    size_mb = out_path.stat().st_size / 1e6
    log.info("built %s (%.1f MB, %d items, %d images)", out_path, size_mb, len(included), len(images.images))
    epubcheck(out_path)

    if args.dry_run:
        log.info("dry run: not sending, not updating Gmail or state")
        if gmail:
            gmail.__exit__(None, None, None)
        return 0

    if not (cfg.gmail_address and cfg.gmail_app_password and cfg.kindle_email):
        log.error("GMAIL_ADDRESS, GMAIL_APP_PASSWORD and KINDLE_EMAIL are required to send")
        return 2

    send_to_kindle(out_path, f"{cfg.title} {date_str}", cfg.gmail_address, cfg.gmail_app_password, cfg.kindle_email)
    log.info("sent to Kindle")

    processed = included + dropped
    if gmail:
        try:
            gmail.mark_done([i for i in processed if i.imap_uid])
        finally:
            gmail.__exit__(None, None, None)
    state.mark([uid for i in processed for uid in i.all_uids()] + [d.uid for d in dupes])
    state.save(now)
    return 0


def main() -> None:
    sys.exit(run())


if __name__ == "__main__":
    main()
