"""微信读书 (weread.qq.com): QR login and 公众号 article lists.

WeRead exposes every 公众号 as a "book" with id MP_WXS_<number-inside-__biz>.
Using it keeps the 公众号后台 quota free; no 公众号 of your own is needed.
"""
from __future__ import annotations

import io
import logging
import threading
import time

import httpx
import segno

from . import db
from .base import UA, AuthExpired, Entry, RateLimited, SourceError, cookies_dump, cookies_load

log = logging.getLogger("wxrss")

BASE = "https://weread.qq.com"
HEADERS = {"User-Agent": UA, "Referer": BASE + "/", "Accept": "application/json, text/plain, */*"}
AUTH_ERRCODES = {-2010, -2012}   # session invalid / login timed out

KEY = "weread_session"   # {"cookies": [...], "vid": "...", "logged_at": ts, "expired": bool}


def session() -> dict | None:
    return db.get(KEY)


def logged_in() -> bool:
    s = session()
    return bool(s and s.get("vid") and not s.get("expired"))


def mark_expired(reason: str) -> None:
    s = session() or {}
    s["expired"] = True
    s["expired_reason"] = reason
    s["expired_at"] = db.now()
    db.put(KEY, s)


def _save(client: httpx.Client, vid: str) -> None:
    db.put(KEY, {"cookies": cookies_dump(client.cookies), "vid": str(vid), "logged_at": db.now(), "expired": False})


# ---- QR login ---------------------------------------------------------------

class Login:
    _lock = threading.Lock()
    _current: "Login | None" = None

    def __init__(self) -> None:
        self.client = httpx.Client(headers=HEADERS, timeout=80, follow_redirects=True)
        self.uid: str | None = None
        self.started = time.time()
        self.done = False

    @classmethod
    def start(cls) -> bytes:
        """Begin a new login and return the QR code as SVG."""
        with cls._lock:
            if cls._current:
                cls._current.client.close()
            login = cls()
            cls._current = login
        r = login.client.get(f"{BASE}/api/auth/getLoginUid")
        r.raise_for_status()
        login.uid = (r.json() or {}).get("uid")
        if not login.uid:
            raise SourceError(f"微信读书没有返回登录 uid: {r.text[:200]}")
        buf = io.BytesIO()
        segno.make(f"{BASE}/web/confirm?uid={login.uid}", error="m").save(buf, kind="svg", scale=6, border=2)
        return buf.getvalue()

    @classmethod
    def poll(cls) -> dict:
        """Long-polls WeRead (up to ~70 s). Returns {"state": ..., "msg": ...}."""
        login = cls._current
        if login is None or not login.uid:
            return {"state": "none", "msg": "请先刷新二维码"}
        if login.done:
            return {"state": "ok", "msg": "已登录"}
        if time.time() - login.started > 300:
            return {"state": "expired", "msg": "二维码已过期，请刷新"}
        try:
            r = login.client.get(f"{BASE}/api/auth/getLoginInfo", params={"uid": login.uid, "otp": ""})
        except httpx.TimeoutException:
            return {"state": "waiting", "msg": "等待扫码"}
        try:
            data = r.json() or {}
        except ValueError:
            data = {}
        code = data.get("logicCode")
        if code == "LOGIN_TIMEOUT" or not data:
            return {"state": "waiting", "msg": "等待扫码"}
        if code == "NEED_OTP":
            return {"state": "expired", "msg": "微信读书要求输入验证码，暂不支持，请稍后再试"}
        vid = data.get("webLoginVid") or data.get("vid") or data.get("userVid")
        skey = login.client.cookies.get("wr_skey") or data.get("accessToken") or data.get("skey")
        if not vid or not skey:
            return {"state": "waiting", "msg": "等待确认"}
        login.client.cookies.set("wr_vid", str(vid), domain=".weread.qq.com")
        login.client.cookies.set("wr_skey", str(skey), domain=".weread.qq.com")
        _save(login.client, vid)
        login.done = True
        log.info("微信读书登录成功")
        try:
            renew()
        except SourceError as e:
            log.warning("微信读书登录后续期失败: %s", e)
        return {"state": "ok", "msg": "登录成功"}


# ---- API calls ----------------------------------------------------------------

def _client() -> tuple[httpx.Client, str]:
    s = session()
    if not s or not s.get("vid"):
        raise AuthExpired("微信读书未登录")
    c = httpx.Client(headers=HEADERS, timeout=30, follow_redirects=True)
    cookies_load(c.cookies, s.get("cookies"))
    return c, s["vid"]


def renew() -> None:
    """Refresh wr_skey; WeRead's web session otherwise times out within a few hours."""
    c, vid = _client()
    with c:
        r = c.post(f"{BASE}/web/login/renewal", json={"rq": "%2Fweb%2Fbook%2Fread", "ql": True})
        data = r.json() if r.content else {}
        if data.get("errCode") in AUTH_ERRCODES or r.status_code == 401:
            mark_expired(f"renewal errCode {data.get('errCode')}")
            raise AuthExpired(f"微信读书登录失效 (errCode {data.get('errCode')})")
        if data.get("errCode"):
            raise SourceError(f"微信读书续期失败 errCode {data.get('errCode')}")
        _save(c, vid)


def _link(review: dict) -> str | None:
    info = review.get("mpInfo") or {}
    token = info.get("originalId")
    if not token:
        rid = review.get("reviewId") or ""
        token = rid.rsplit("_", 1)[-1] if rid.startswith("MP_WXS_") and rid.count("_") >= 3 else None
    if not token:
        return None
    return "https://mp.weixin.qq.com/s/" + token.replace("~", "_")


def articles(account_id: str, count: int = 5) -> list[Entry]:
    """Newest articles of one account (first page only)."""
    c, _ = _client()
    with c:
        r = c.get(f"{BASE}/web/mp/articles", params={"bookId": f"MP_WXS_{account_id}", "offset": "0"})
        if r.status_code == 429:
            raise RateLimited("微信读书限流 (HTTP 429)")
        if r.status_code == 401:
            mark_expired("HTTP 401")
            raise AuthExpired("微信读书登录失效 (HTTP 401)")
        r.raise_for_status()
        data = r.json() or {}
    err = data.get("errCode")
    if err in AUTH_ERRCODES:
        mark_expired(f"errCode {err}")
        raise AuthExpired(f"微信读书登录失效 (errCode {err} {data.get('errMsg', '')})")
    if err:
        raise SourceError(f"微信读书返回错误 errCode {err} {data.get('errMsg', '')}")
    out: list[Entry] = []
    for group in data.get("reviews") or []:
        for sub in group.get("subReviews") or [group]:
            review = sub.get("review") or {}
            info = review.get("mpInfo") or {}
            link = _link(review)
            if not link or not info.get("title"):
                continue
            out.append(Entry(
                link=link,
                title=info["title"].strip(),
                published=int(info.get("time") or review.get("createTime") or time.time()),
                digest=(info.get("content") or "").strip()[:200] or None,
                cover=info.get("pic_url") or None,
            ))
    out.sort(key=lambda e: e.published, reverse=True)
    return out[:count]
