"""Social-media posts (X, Weibo, Xiaohongshu): de-duplication and X-specific formatting."""

from __future__ import annotations

import re
from html import escape, unescape
from urllib.parse import urlparse

from bs4 import BeautifulSoup, NavigableString, Tag

from .models import Item

# RSSHub's X retweet header. readable=1: "<small>RT&ensp;<a href='https://x.com/h'>Name</a></small><br>",
# otherwise just "RT&ensp;Name<br>".
_RT_LINKED = re.compile(
    r"^\s*(?:<small>)?\s*RT(?:&ensp;| |\s)+<a href=['\"]https?://(?:x|twitter)\.com/(\w+)['\"][^>]*>(.*?)</a>\s*(?:</small>)?\s*<br\s*/?>",
    re.S,
)
_RT_PLAIN = re.compile(r"^\s*RT(?:&ensp;| |\s)+([^<]{1,80}?)\s*<br\s*/?>", re.S)
_REPLY = re.compile(r"^(\s*)Re ")
_X_HOST = re.compile(r"^https?://(www\.)?(x|twitter)\.com/", re.I)
_X_PROFILE = re.compile(r"^https?://(?:www\.)?(?:x|twitter)\.com/(\w+)/?$", re.I)

# stops at CJK text/punctuation, which often follows a URL without a space
URL_RE = re.compile(r"https?://[^\s<>\"'　-〿一-鿿！-｠]+")
_TRAILING = ".,;:!?)]}'\"…"
LINK_MARK = "↗"  # present in Kindle's CJK fonts, unlike the 🔗 emoji
_NO_LINKIFY = {"a", "pre", "code"}


def is_x_post(item: Item) -> bool:
    return bool(item.link and _X_HOST.match(item.link))


def _split_rt(html: str) -> tuple[str | None, str | None, str]:
    """(handle, name, rest) when the post is a retweet, else (None, None, html)."""
    m = _RT_LINKED.match(html)
    if m:
        return m.group(1), unescape(re.sub(r"<[^>]+>", "", m.group(2))).strip(), html[m.end():]
    m = _RT_PLAIN.match(html)
    if m:
        return None, unescape(m.group(1)).strip(), html[m.end():]
    return None, None, html


def format_x_post(html: str, link: str | None) -> str:
    """Make RSSHub's X markup readable on Kindle: retweet/quote headers with @handle, videos as poster + link."""
    handle, name, rest = _split_rt(html or "")
    rest = _REPLY.sub(r"\1↩ 回复 ", rest, count=1)
    soup = BeautifulSoup(rest, "lxml")
    body = soup.body or soup

    # Quoted tweet: "Name:&ensp;text … Link: url" -> header line "引用 @h（Name）", link "↗ 原推"
    for q in body.select("div.rsshub-quote"):
        bq = q.find("blockquote") or q
        author = bq.find("a", href=_X_PROFILE)
        if author:
            h = _X_PROFILE.match(author["href"]).group(1)
            header = BeautifulSoup(_header_html("引用", h, author.get_text(strip=True)), "lxml").p
            nxt = author.next_sibling
            if isinstance(nxt, NavigableString):
                nxt.replace_with(re.sub(r"^\s*[:：]\s*", "", str(nxt)))
            author.replace_with(header)
        for small in bq.find_all("small"):
            a = small.find("a", href=True)
            if a and small.get_text(strip=True).startswith("Link:"):
                new = soup.new_tag("a", href=a["href"])
                new.string = f"{LINK_MARK} 原推"
                small.replace_with(new)
        new_bq = soup.new_tag("blockquote")
        for child in list(bq.contents):
            new_bq.append(child.extract())
        q.replace_with(new_bq)

    # Videos can't play on Kindle: keep the poster frame and a link to the tweet
    for v in body.find_all("video"):
        repl = soup.new_tag("p")
        if v.get("poster"):
            repl.append(soup.new_tag("img", src=v["poster"]))
        if link:
            a = soup.new_tag("a", href=link)
            a.string = "[视频]"
            repl.append(a)
        v.replace_with(repl)

    inner = "".join(str(c) for c in body.contents)
    if name is None:
        return inner
    return _header_html("转发", handle, name) + f"<blockquote>{inner}</blockquote>"


def _header_html(verb: str, handle: str | None, name: str) -> str:
    if handle:
        who = f'<a href="https://x.com/{escape(handle, quote=True)}">@{escape(handle)}</a>'
        if name and name.lower() != handle.lower():
            who += f"（{escape(name)}）"
    else:
        who = escape(name)
    return f'<p class="rt">{verb} {who}</p>'


def _short_label(url: str) -> str:
    host = urlparse(url).netloc.lower()
    host = host[4:] if host.startswith("www.") else host
    return f"{LINK_MARK} {host or '链接'}"


def shorten_links(html: str) -> str:
    """Bare URLs become links, and links whose text is a long URL show "↗ domain" instead."""
    soup = BeautifulSoup(html or "", "lxml")
    body = soup.body or soup
    for a in body.find_all("a", href=True):
        text = a.get_text(strip=True)
        if text.startswith(("http://", "https://", "www.")) or text == a["href"]:
            a.string = _short_label(a["href"])
    for node in list(body.find_all(string=URL_RE)):
        if any(p.name in _NO_LINKIFY for p in node.parents if isinstance(p, Tag)):
            continue
        s, pieces, pos = str(node), [], 0
        for m in URL_RE.finditer(s):
            url = m.group(0).rstrip(_TRAILING)
            pieces.append(NavigableString(s[pos : m.start()]))
            a = soup.new_tag("a", href=url)
            a.string = _short_label(url)
            pieces.append(a)
            pos = m.start() + len(url)
        pieces.append(NavigableString(s[pos:]))
        for p in pieces:
            node.insert_before(p)
        node.extract()
    return "".join(str(c) for c in body.contents)


def _dedupe_key(item: Item) -> tuple[str, bool]:
    """(normalised text, is_repost). Short posts get a unique key so they are never merged."""
    handle, name, rest = _split_rt(item.html or "") if is_x_post(item) else (None, None, item.html or "")
    text = BeautifulSoup(rest, "lxml").get_text(" ", strip=True)
    text = URL_RE.sub("", text)
    text = re.sub(r"\W+", "", text).lower()[:300]
    if len(text) < 12:
        return item.uid, name is not None
    return text, name is not None


def drop_duplicate_posts(items: list[Item]) -> tuple[list[Item], list[Item]]:
    """Across all social sources, keep one copy of the same post (an original beats a repost, then the earliest)."""
    best: dict[str, Item] = {}
    rank: dict[str, tuple] = {}
    for item in items:
        if not item.daily_merge:
            continue
        key, repost = _dedupe_key(item)
        r = (repost, item.published)
        if key not in best or r < rank[key]:
            best[key], rank[key] = item, r
    keep_ids = {id(i) for i in best.values()}
    kept = [i for i in items if not i.daily_merge or id(i) in keep_ids]
    dupes = [i for i in items if i.daily_merge and id(i) not in keep_ids]
    return kept, dupes
