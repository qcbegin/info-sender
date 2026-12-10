"""Download a public article page (mp.weixin.qq.com/s/…) and keep only the body.

This path needs no login and does not touch the 公众号后台 quota.
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from urllib.parse import parse_qs, urlparse

import httpx
from bs4 import BeautifulSoup

log = logging.getLogger("wxrss")

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
HEADERS = {
    "User-Agent": UA,
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
}

# Pages WeChat serves instead of the article.
BLOCK_MARKERS = ("环境异常", "当前环境异常", "完成验证后即可继续访问", "wappoc_appmsgcaptcha")
GONE_MARKERS = ("该内容已被发布者删除", "此内容因违规无法查看", "该公众号已迁移", "内容已删除", "此内容发送失败无法查看")

DROP_TAGS = ("script", "style", "iframe", "mpvoice", "mp-miniprogram", "qqmusic", "mpprofile", "svg")
KEEP_ATTRS = {"src", "href", "alt", "title", "colspan", "rowspan"}


class Blocked(Exception):
    """WeChat showed a captcha / '环境异常' page: stop fetching for a while."""


class Gone(Exception):
    """Article deleted or unavailable: don't retry."""


@dataclass
class Page:
    html: str
    title: str | None
    author: str | None
    published: int | None
    biz: str | None
    account_name: str | None


def biz_of(url: str) -> str | None:
    """The account id (__biz) in a long-form article link, if present."""
    vals = parse_qs(urlparse(url).query).get("__biz")
    return vals[0] if vals else None


def _meta(soup: BeautifulSoup, prop: str) -> str | None:
    tag = soup.find("meta", attrs={"property": prop}) or soup.find("meta", attrs={"name": prop})
    return tag.get("content").strip() if tag and tag.get("content") else None


def _clean(node) -> str:
    for tag in node.find_all(DROP_TAGS):
        tag.decompose()
    for img in node.find_all("img"):
        src = img.get("data-src") or img.get("src") or ""
        img.attrs = {"src": src} if src else {}
        if not src:
            img.decompose()
    for tag in node.find_all(True):
        if tag.name != "img":
            tag.attrs = {k: v for k, v in tag.attrs.items() if k in KEEP_ATTRS}
    html = node.decode_contents()
    return re.sub(r"\n{3,}", "\n\n", html).strip()


def parse(text: str, url: str) -> Page:
    if any(m in text for m in BLOCK_MARKERS):
        raise Blocked("WeChat verification page")
    soup = BeautifulSoup(text, "lxml")
    body = soup.select_one("#js_content") or soup.select_one(".rich_media_content")
    if body is None:
        if any(m in text for m in GONE_MARKERS):
            raise Gone("article unavailable")
        raise ValueError("no #js_content in page")

    published = None
    m = re.search(r"""var\s+ct\s*=\s*["']?(\d{9,11})""", text) or re.search(r"""create_time\s*[:=]\s*["']?(\d{9,11})""", text)
    if m:
        published = int(m.group(1))
    tag = soup.select_one("#js_name")
    account_name = tag.get_text(strip=True) if tag else None
    if not account_name:
        m = re.search(r"""var\s+nickname\s*=\s*(?:htmlDecode\()?["']([^"']+)["']""", text)
        account_name = m.group(1) if m else None
    author = _meta(soup, "og:article:author") or account_name
    biz = biz_of(url)
    if not biz:
        m = re.search(r"""var\s+biz\s*=\s*["']([^"']+)["']""", text) or re.search(r"""__biz=([A-Za-z0-9=]+)""", text)
        biz = m.group(1) if m else None
    return Page(html=_clean(body), title=_meta(soup, "og:title"), author=author, published=published, biz=biz,
                account_name=account_name)


def fetch(client: httpx.Client, url: str) -> Page:
    resp = client.get(url, headers=HEADERS, timeout=30, follow_redirects=True)
    resp.raise_for_status()
    return parse(resp.text, str(resp.url))
