"""Download a public article page (mp.weixin.qq.com/s/…) and keep only the body.

This path needs no login and does not touch the 公众号后台 quota.
"""
from __future__ import annotations

import hashlib
import html as htmllib
import logging
import os
import re
from dataclasses import dataclass
from urllib.parse import parse_qs, urlparse

import httpx
from bs4 import BeautifulSoup

from .config import settings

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


def _js_unescape(s: str) -> str:
    def rep(m: re.Match) -> str:
        e = m.group(1)
        if e[0] in "xu" and len(e) > 1:
            return chr(int(e[1:], 16))
        return {"n": "\n", "r": "", "t": "\t"}.get(e, e)
    return htmllib.unescape(re.sub(r"\\(x[0-9a-fA-F]{2}|u[0-9a-fA-F]{4}|.)", rep, s))


def _js_string(text: str, name: str) -> str | None:
    """Value of `name: '...'`, `name = "..."` or `name = htmlDecode("...")` in the page's scripts."""
    m = re.search(name + r"""\s*[:=]\s*(?:htmlDecode\()?(['"])((?:\\.|(?!\1).)*)\1""", text, re.S)
    return _js_unescape(m.group(2)).strip() if m and m.group(2).strip() else None


def _picture_post(text: str, soup: BeautifulSoup) -> str | None:
    """微信图文 / 图片消息: pictures in a JS list, text in content_noencode or #js_image_desc."""
    start = text.find("picture_page_info_list")
    scope = text[start:start + 60000] if start >= 0 else ""
    urls = [_js_unescape(u) for u in re.findall(r"""cdn_url["']?\s*:\s*["']([^"']+)["']""", scope)]
    if not urls:
        og = _meta(soup, "og:image") or _meta(soup, "twitter:image")
        urls = [og] if og else []
    urls = list(dict.fromkeys(u.replace("http://", "https://", 1) for u in urls if "mmbiz" in u or u.startswith("http")))

    desc = soup.select_one("#js_image_desc")
    words = _js_string(text, "content_noencode") or (desc.get_text("\n", strip=True) if desc else None) \
        or _js_string(text, "desc") or _meta(soup, "og:description") or _meta(soup, "description")
    if not urls and not words:
        return None
    parts = [f'<p><img src="{htmllib.escape(u)}"/></p>' for u in urls]
    if words:
        parts += [f"<p>{htmllib.escape(line, quote=False)}</p>" for line in words.splitlines() if line.strip()]
    return "\n".join(parts)


def parse(text: str, url: str) -> Page:
    if any(m in text for m in BLOCK_MARKERS):
        raise Blocked("WeChat verification page")
    soup = BeautifulSoup(text, "lxml")
    body = soup.select_one("#js_content") or soup.select_one(".rich_media_content")
    html = _clean(body) if body is not None else None
    if not html:
        if any(m in text for m in GONE_MARKERS):
            raise Gone("article unavailable")
        html = _picture_post(text, soup)
    if not html:
        raise ValueError("no article body in page")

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
    return Page(html=html, title=_meta(soup, "og:title"), author=author, published=published, biz=biz,
                account_name=account_name)


def _save_debug(url: str, text: str) -> str:
    """Keep the last few unparseable pages in data/debug/ for diagnosis."""
    folder = os.path.join(settings.data_dir, "debug")
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, hashlib.sha1(url.encode()).hexdigest()[:12] + ".html")
    with open(path, "w", encoding="utf-8") as f:
        f.write(f"<!-- {url} -->\n{text}")
    old = sorted((os.path.join(folder, n) for n in os.listdir(folder)), key=os.path.getmtime)
    for extra in old[:-20]:
        os.remove(extra)
    return path


def fetch(client: httpx.Client, url: str) -> Page:
    resp = client.get(url, headers=HEADERS, timeout=30, follow_redirects=True)
    resp.raise_for_status()
    try:
        return parse(resp.text, str(resp.url))
    except ValueError as e:
        path = _save_debug(url, resp.text)
        raise ValueError(f"{e}（页面已存到 {path}）") from e
