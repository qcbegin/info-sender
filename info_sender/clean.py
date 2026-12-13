"""Turn feed / newsletter HTML into simple, Kindle-friendly XHTML fragments.

Kindle Scribe refuses handwriting (Active Canvas) in documents that contain tables, SVG,
audio/video or MathML, so all of those are flattened or removed here.
"""

from __future__ import annotations

import hashlib
import io
import re
from dataclasses import dataclass, field
from urllib.parse import urljoin, urlparse

import httpx
from bs4 import BeautifulSoup, Comment, NavigableString, Tag
from PIL import Image

REMOVE_TAGS = [
    "script", "style", "noscript", "iframe", "object", "embed", "svg", "math", "video", "audio",
    "source", "track", "canvas", "form", "input", "button", "select", "textarea", "head", "title",
    "meta", "link", "map", "area", "template",
]
TABLE_TAGS = ["table", "thead", "tbody", "tfoot", "tr", "td", "th", "caption", "colgroup", "col", "center", "font"]
KEEP_ATTRS = {"a": {"href"}, "img": {"src", "alt"}}
BOILERPLATE_RE = re.compile(
    r"unsubscribe|取消订阅|退订|view (this|it)? ?in (your )?browser|在浏览器中查看|manage (your )?(subscription|preferences)"
    r"|update your preferences|email preferences|forward(ed)? to a friend",
    re.I,
)
TRACKER_HOSTS = ("list-manage.com/track", "open.substack.com/pub", "pixel", "beacon", "/track/open", "mailtrack")

# Short blocks that are newsletter chrome rather than content (Substack and friends).
CHROME_BLOCK_RE = re.compile(
    r"^(like|comment|restack|share|subscribe|subscribed|read in app|open in app|get the app|start writing"
    r"|start your substack|upgrade to paid|pledge your support|listen now|watch now|leave a comment"
    r"|share this post|give a gift subscription|refer a friend)$"
    r"|forwarded this email|private podcast setup|set up your podcast app|you'?re currently a free subscriber"
    r"|you'?re receiving this|this email was sent|substack inc|548 market street|©\s*20\d\d"
    r"|thanks for reading .{0,80} subscribe|is a reader-supported publication",
    re.I,
)
CHROME_BLOCK_MAX_CHARS = 220

# Links to video players: the thumbnail can't play on Kindle, keep a short text link instead.
VIDEO_LINK_RE = re.compile(
    r"video\.weibo\.com|weibo\.com/tv/|weibo\.cn/s/video|youtube\.com/watch|youtu\.be/|bilibili\.com/video"
    r"|vimeo\.com/\d|xiaohongshu\.com/.*video",
    re.I,
)
# "…cbvivi的微博视频", its truncated form "…cbvivi的微博...", and the "[图片]" placeholder
VIDEO_LABEL_RE = re.compile(r"(\s*\S{0,30}的(微博视频|视频|微博)(\.\.\.|…)?|\s*\[图片\])+$")

# Icons, avatars, logos, app-store badges: anything with a short side below this is dropped.
IMG_MIN_SHORT_SIDE = 100
IMG_MAX_SIDE = 1200
IMG_QUALITY = 70
IMG_MAX_BYTES_SRC = 8 * 1024 * 1024


@dataclass
class EpubImage:
    filename: str
    data: bytes
    media_type: str = "image/jpeg"


@dataclass
class ImageStore:
    client: httpx.Client
    images: dict[str, EpubImage] = field(default_factory=dict)  # src url -> image
    rejected: set[str] = field(default_factory=set)
    failures: int = 0
    too_small: int = 0

    def get(self, src: str, referer: str | None) -> EpubImage | None:
        if src in self.images:
            return self.images[src]
        if src in self.rejected:
            return None
        try:
            headers = {"User-Agent": "Mozilla/5.0"}
            if referer:
                headers["Referer"] = referer
            if "sinaimg.cn" in src:
                headers["Referer"] = "https://weibo.com/"
            resp = self.client.get(src, headers=headers, timeout=30, follow_redirects=True)
            resp.raise_for_status()
            if len(resp.content) > IMG_MAX_BYTES_SRC:
                raise ValueError("image too large")
            img = Image.open(io.BytesIO(resp.content))
            img.load()
            if min(img.width, img.height) < IMG_MIN_SHORT_SIDE:
                self.too_small += 1
                self.rejected.add(src)
                return None
            if getattr(img, "is_animated", False):
                img.seek(0)
            img = img.convert("L")  # grayscale: e-ink, and much smaller
            img.thumbnail((IMG_MAX_SIDE, IMG_MAX_SIDE))
            out = io.BytesIO()
            img.save(out, format="JPEG", quality=IMG_QUALITY, optimize=True, progressive=False)
        except Exception:
            self.failures += 1
            self.rejected.add(src)
            return None
        name = "images/" + hashlib.sha1(src.encode()).hexdigest()[:16] + ".jpg"
        image = EpubImage(filename=name, data=out.getvalue())
        self.images[src] = image
        return image


def _is_tracker(src: str, tag: Tag) -> bool:
    w, h = tag.get("width"), tag.get("height")
    if (w in ("0", "1") or h in ("0", "1")):
        return True
    return any(t in src for t in TRACKER_HOSTS)


def _flatten_tables(soup: BeautifulSoup) -> None:
    # Cells become blocks, rows/tables disappear. Newsletters use tables only for layout.
    for tag in soup.find_all(["td", "th"]):
        tag.name = "div"
    for tag in soup.find_all(TABLE_TAGS):
        tag.unwrap()


def _drop_boilerplate(soup: BeautifulSoup) -> None:
    for a in soup.find_all("a"):
        text = a.get_text(" ", strip=True)
        if BOILERPLATE_RE.search(text) or BOILERPLATE_RE.search(a.get("href", "")):
            # Remove the whole small block that holds the link (footer lines).
            parent = a.parent
            if isinstance(parent, Tag) and parent.name in ("p", "div", "span", "li") and len(parent.get_text(strip=True)) < 300:
                parent.decompose()
            else:
                a.decompose()


def _replace_video_links(soup: BeautifulSoup) -> None:
    for a in soup.find_all("a", href=VIDEO_LINK_RE):
        new = soup.new_tag("a", href=a["href"])
        new.string = "[视频]"
        a.replace_with(new)


def _drop_newsletter_chrome(soup: BeautifulSoup) -> None:
    # Innermost-first so we remove the smallest block that matches, never the article wrapper.
    blocks = soup.find_all(["p", "div", "li", "span", "a", "h3", "h4", "h5", "h6"])
    for tag in reversed(blocks):
        if tag.decomposed:
            continue
        text = tag.get_text(" ", strip=True)
        if not text or len(text) > CHROME_BLOCK_MAX_CHARS:
            continue
        if CHROME_BLOCK_RE.search(text):
            tag.decompose()


def _strip_empty(soup: BeautifulSoup) -> None:
    changed = True
    while changed:
        changed = False
        for tag in soup.find_all(["div", "p", "span", "section", "li", "ul", "ol", "a", "strong", "em", "b", "i"]):
            if not tag.get_text(strip=True) and not tag.find("img"):
                tag.decompose()
                changed = True


def clean_html(html: str, base_url: str | None, images: ImageStore | None, referer: str | None = None) -> str:
    soup = BeautifulSoup(html or "", "lxml")
    body = soup.body or soup

    for c in body.find_all(string=lambda s: isinstance(s, Comment)):
        c.extract()
    for tag in body.find_all(REMOVE_TAGS):
        tag.decompose()
    # Hidden preheader text in newsletters
    for tag in body.find_all(style=re.compile(r"display\s*:\s*none|max-height\s*:\s*0|opacity\s*:\s*0", re.I)):
        tag.decompose()

    _flatten_tables(soup)
    _replace_video_links(soup)
    _drop_boilerplate(soup)
    _drop_newsletter_chrome(soup)

    for img in body.find_all("img"):
        src = img.get("data-src") or img.get("data-original") or img.get("src") or ""
        if src.startswith("//"):
            src = "https:" + src
        if base_url and src and not urlparse(src).scheme:
            src = urljoin(base_url, src)
        if not src.startswith("http") or _is_tracker(src, img) or images is None:
            img.decompose()
            continue
        stored = images.get(src, referer)
        if stored is None:
            img.decompose()
            continue
        img.attrs = {"src": stored.filename, "alt": img.get("alt", "") or ""}

    for tag in body.find_all(True):
        allowed = KEEP_ATTRS.get(tag.name, set())
        own_class = tag.name == "p" and tag.get("class") == ["rt"]  # repost header from social.py
        tag.attrs = {k: v for k, v in tag.attrs.items() if k in allowed}
        if own_class:
            tag["class"] = "rt"
        if tag.name == "a":
            href = tag.get("href", "")
            if base_url and href and not urlparse(href).scheme:
                tag["href"] = urljoin(base_url, href)
            if not tag.get("href", "").startswith(("http://", "https://")):
                tag.unwrap()
        elif tag.name in ("h1",):
            tag.name = "h3"  # article title is the only h2
        elif tag.name in ("h2",):
            tag.name = "h3"

    _strip_empty(soup)

    out = "".join(str(c) for c in body.contents)
    out = re.sub(r"(<br/?>\s*){3,}", "<br/><br/>", out)
    return out.strip()


def clean_title(title: str) -> str:
    """Drop the '…的微博视频' suffix RSSHub appends to Weibo video posts."""
    return VIDEO_LABEL_RE.sub("", title).strip() or title


def text_length(html: str) -> int:
    return len(BeautifulSoup(html or "", "lxml").get_text(strip=True))
