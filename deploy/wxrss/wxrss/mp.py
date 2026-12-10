"""公众号后台 (mp.weixin.qq.com): QR login, account search, article list.

Needs a 公众号 you administer. Its list API is the one WeChat rate-limits hard
("freq control", ret 200013), so we call it as little as possible.
"""
from __future__ import annotations

import logging
import re
import threading
import time
import uuid

import httpx

from . import db
from .base import UA, AuthExpired, Entry, RateLimited, SourceError, cookies_dump, cookies_load

log = logging.getLogger("wxrss")

BASE = "https://mp.weixin.qq.com"
HEADERS = {"User-Agent": UA, "Referer": BASE + "/"}
COMMON = {"lang": "zh_CN", "f": "json", "ajax": "1"}

RET_FREQ = 200013      # frequencey control
RET_INVALID = 200003   # invalid session
AUTH_RETS = {RET_INVALID, 200040, 200041}

KEY = "mp_session"     # {"cookies": [...], "token": "...", "logged_at": ts, "expired": bool}


def session() -> dict | None:
    return db.get(KEY)


def logged_in() -> bool:
    s = session()
    return bool(s and s.get("token") and not s.get("expired"))


def mark_expired(reason: str) -> None:
    s = session() or {}
    s["expired"] = True
    s["expired_reason"] = reason
    s["expired_at"] = db.now()
    db.put(KEY, s)


# ---- QR login ---------------------------------------------------------------

class Login:
    """One in-progress QR login (only one at a time)."""

    _lock = threading.Lock()
    _current: "Login | None" = None

    def __init__(self) -> None:
        self.client = httpx.Client(headers=HEADERS, timeout=20, follow_redirects=True)
        self.fingerprint = uuid.uuid4().hex
        self.started = time.time()
        self.done = False

    @classmethod
    def start(cls) -> bytes:
        """Begin a new login and return the QR code PNG."""
        with cls._lock:
            if cls._current:
                cls._current.client.close()
            login = cls()
            cls._current = login
        c = login.client
        r = c.post(f"{BASE}/cgi-bin/bizlogin", params={"action": "startlogin"}, data={
            "userlang": "zh_CN", "redirect_url": "/cgi-bin/home?t=home/index&lang=zh_CN", "login_type": "3",
            "sessionid": str(int(time.time() * 1000)), "fingerprint": login.fingerprint, "token": "", **COMMON,
        })
        r.raise_for_status()
        r = c.get(f"{BASE}/cgi-bin/scanloginqrcode", params={
            "action": "getqrcode", "uuid": c.cookies.get("uuid") or "", "random": str(int(time.time() * 1000)),
        })
        r.raise_for_status()
        if "image" not in r.headers.get("content-type", ""):
            raise SourceError("公众号后台没有返回二维码图片")
        return r.content

    @classmethod
    def poll(cls) -> dict:
        """Returns {"state": waiting|scanned|ok|expired|none, "msg": str}."""
        login = cls._current
        if login is None:
            return {"state": "none", "msg": "请先刷新二维码"}
        if login.done:
            return {"state": "ok", "msg": "已登录"}
        if time.time() - login.started > 300:
            return {"state": "expired", "msg": "二维码已过期，请刷新"}
        r = login.client.get(f"{BASE}/cgi-bin/scanloginqrcode", params={
            "action": "ask", "fingerprint": login.fingerprint, "token": "", **COMMON})
        data = r.json() if r.headers.get("content-type", "").startswith(("application/json", "text/")) else {}
        status = data.get("status")
        if status in (1, 3):
            login._finish()
            return {"state": "ok", "msg": "登录成功"}
        if status in (2, 4, 6):
            return {"state": "scanned", "msg": "已扫码，请在手机上确认"}
        if status == 5:
            return {"state": "expired", "msg": "这个微信没有绑定可登录的公众号"}
        return {"state": "waiting", "msg": "等待扫码"}

    def _finish(self) -> None:
        c = self.client
        r = c.post(f"{BASE}/cgi-bin/bizlogin", params={"action": "login"}, data={
            "userlang": "zh_CN", "redirect_url": "", "cookie_forbidden": "0", "cookie_cleaned": "0",
            "plugin_used": "0", "login_type": "3", "fingerprint": self.fingerprint, "token": "", **COMMON,
        })
        r.raise_for_status()
        m = re.search(r"token=(\d+)", r.text)
        if not m:
            raise SourceError(f"登录后没拿到 token: {r.text[:200]}")
        db.put(KEY, {"cookies": cookies_dump(c.cookies), "token": m.group(1), "logged_at": db.now(), "expired": False})
        self.done = True
        log.info("公众号后台登录成功")


# ---- API calls ----------------------------------------------------------------

def _client() -> tuple[httpx.Client, str]:
    s = session()
    if not s or not s.get("token"):
        raise AuthExpired("公众号后台未登录")
    c = httpx.Client(headers=HEADERS, timeout=30, follow_redirects=True)
    cookies_load(c.cookies, s.get("cookies"))
    return c, s["token"]


def _check(data: dict) -> None:
    ret = (data.get("base_resp") or {}).get("ret", 0)
    if ret == 0:
        return
    msg = (data.get("base_resp") or {}).get("err_msg", "")
    if ret == RET_FREQ:
        raise RateLimited(f"公众号后台限流 (ret {ret} {msg})")
    if ret in AUTH_RETS:
        mark_expired(f"ret {ret} {msg}")
        raise AuthExpired(f"公众号后台登录失效 (ret {ret} {msg})")
    raise SourceError(f"公众号后台返回错误 ret {ret} {msg}")


def search(name: str, count: int = 5) -> list[dict]:
    """Search accounts by name. Costs one call of the rate-limited quota."""
    c, token = _client()
    with c:
        r = c.get(f"{BASE}/cgi-bin/searchbiz", params={
            "action": "search_biz", "begin": "0", "count": str(count), "query": name, "token": token, **COMMON})
        r.raise_for_status()
        data = r.json()
    _check(data)
    return [{"biz": a.get("fakeid"), "name": a.get("nickname"), "alias": a.get("alias"),
             "avatar": a.get("round_head_img")} for a in data.get("list") or [] if a.get("fakeid")]


def articles(biz: str, count: int = 5) -> list[Entry]:
    """Newest `count` articles of one account (first page only)."""
    c, token = _client()
    with c:
        r = c.get(f"{BASE}/cgi-bin/appmsg", params={
            "action": "list_ex", "begin": "0", "count": str(count), "fakeid": biz, "type": "9",
            "query": "", "token": token, **COMMON})
        r.raise_for_status()
        data = r.json()
    _check(data)
    out = []
    for a in data.get("app_msg_list") or []:
        if a.get("is_deleted") or not a.get("link"):
            continue
        out.append(Entry(
            link=a["link"].replace("http://", "https://", 1),
            title=(a.get("title") or "").strip() or "(无标题)",
            published=int(a.get("create_time") or a.get("update_time") or time.time()),
            digest=a.get("digest") or None,
            cover=a.get("cover") or None,
        ))
    return out
