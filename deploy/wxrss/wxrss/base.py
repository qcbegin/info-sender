"""Shared types for the two article-list sources."""
from __future__ import annotations

import base64
import binascii
from dataclasses import dataclass

import httpx

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")


class SourceError(Exception):
    """Anything else that went wrong; the next source is tried."""


class AuthExpired(SourceError):
    """Login is gone: needs a new QR scan."""


class RateLimited(SourceError):
    """Server said slow down: stop using this source for a while."""


@dataclass
class Entry:
    link: str
    title: str
    published: int
    digest: str | None = None
    cover: str | None = None
    author: str | None = None


def biz_to_id(biz: str) -> str:
    """'MzA3NjU1NTQwMA==' -> '3076555400' (the number WeRead uses as MP_WXS_<n>)."""
    try:
        raw = base64.b64decode(biz + "=" * (-len(biz) % 4)).decode()
    except (binascii.Error, UnicodeDecodeError) as e:
        raise ValueError(f"bad __biz: {biz!r}") from e
    if not raw.isdigit():
        raise ValueError(f"bad __biz: {biz!r}")
    return raw


def id_to_biz(account_id: str) -> str:
    return base64.b64encode(account_id.encode()).decode()


def cookies_dump(jar: httpx.Cookies) -> list[dict]:
    return [{"name": c.name, "value": c.value, "domain": c.domain, "path": c.path} for c in jar.jar]


def cookies_load(jar: httpx.Cookies, items: list[dict] | None) -> None:
    for c in items or []:
        jar.set(c["name"], c["value"], domain=c.get("domain") or "", path=c.get("path") or "/")
