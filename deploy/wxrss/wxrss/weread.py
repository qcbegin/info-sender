"""微信读书 (weread.qq.com): QR login and 公众号 article lists.

WeRead exposes every 公众号 as a "book" with id MP_WXS_<number-inside-__biz>.
Using it keeps the 公众号后台 quota free; no 公众号 of your own is needed.

Request details follow we-mp-rss (driver/weread_qr.py, core/wx/model/weread_mp.py):
- after the QR scan WeRead hands out a short accessToken and a long refreshToken;
  which cookie combination the server accepts varies, so several are tried and
  each is checked against /web/shelf/sync;
- /web/login/renewal needs wr_rt (the refreshToken) or it answers -2013;
- /web/mp/articles is deprecated for new web sessions (always -2041); /api/mp/cover
  still returns the newest article of an account, so that is the fallback.
"""
from __future__ import annotations

import io
import json
import logging
import threading
import time
from urllib.parse import quote

import httpx
import segno

from . import db
from .base import UA, AuthExpired, Entry, RateLimited, SourceError

log = logging.getLogger("wxrss")

BASE = "https://weread.qq.com"
HEADERS = {
    "User-Agent": UA,
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
    "Origin": BASE,
    "Referer": BASE + "/",
}
# -2012 is sent both for an expired login and for an exhausted quota; -2041 for
# auth / risk control; -2014 for quota. Which one it is gets decided by checking
# the session against /web/shelf/sync.
SUSPECT_ERRCODES = {-2010, -2012, -2013, -2041}
QUOTA_ERRCODES = {-2014}
LIST_DEPRECATED_DAYS = 7

KEY = "weread_session"   # {"cookies": {name: value}, "vid": "...", "logged_at": ts, "expired": bool}


def session() -> dict | None:
    s = db.get(KEY)
    if s and isinstance(s.get("cookies"), list):  # format of the first version: needs a new login
        return {**s, "cookies": {}, "expired": True, "expired_reason": "登录格式已更新，请重新扫码"}
    return s


def logged_in() -> bool:
    s = session()
    return bool(s and s.get("vid") and s.get("cookies") and not s.get("expired"))


def mark_expired(reason: str) -> None:
    s = session() or {}
    s.update(expired=True, expired_reason=reason, expired_at=db.now())
    db.put(KEY, s)


def _save(cookies: dict, vid: str) -> None:
    db.put(KEY, {"cookies": cookies, "vid": str(vid), "logged_at": db.now(), "expired": False})


def _cookie_header(cookies: dict) -> str:
    return "; ".join(f"{k}={v}" for k, v in cookies.items() if v)


def _get(client: httpx.Client, path: str, cookies: dict, params: dict) -> httpx.Response:
    return client.get(f"{BASE}{path}", params=params, headers={**HEADERS, "Cookie": _cookie_header(cookies)})


def _json(r: httpx.Response) -> dict:
    try:
        data = r.json()
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def _errcode(data: dict) -> int:
    try:
        return int(data.get("errCode", data.get("errcode", 0)) or 0)
    except (TypeError, ValueError):
        return 0


def _verify(client: httpx.Client, cookies: dict) -> bool:
    """True if WeRead accepts these cookies as a logged-in web session."""
    try:
        r = _get(client, "/web/shelf/sync", cookies, {"userVid": "", "synckey": 0})
    except httpx.HTTPError:
        return False
    data = _json(r)
    return r.status_code == 200 and not _errcode(data) and any(k in data for k in ("books", "bookCount", "synckey"))


def _renew(client: httpx.Client, cookies: dict) -> dict | None:
    """POST /web/login/renewal; returns the cookies with fresh wr_skey / wr_rt, or None."""
    try:
        r = client.post(f"{BASE}/web/login/renewal",
                        content=json.dumps({"rq": "%2Fweb%2Fbook%2Fread", "ql": True}, separators=(",", ":")),
                        headers={**HEADERS, "Content-Type": "application/json", "Cookie": _cookie_header(cookies)})
    except httpx.HTTPError:
        return None
    data = _json(r)
    if r.status_code != 200 or _errcode(data):
        log.info("微信读书续期失败: HTTP %s errCode %s", r.status_code, _errcode(data))
        return None
    fresh = dict(cookies)
    for name in ("wr_skey", "wr_rt", "wr_vid", "wr_ql"):
        value = r.cookies.get(name)
        if value:
            fresh[name] = value
    if not r.cookies.get("wr_skey") and isinstance(data.get("skey") or data.get("wr_skey"), str):
        fresh["wr_skey"] = data.get("skey") or data.get("wr_skey")
    return fresh


def _candidates(jar: dict, vid: str, access: str, refresh: str) -> list[dict]:
    """Cookie combinations to try, most conservative first (as in we-mp-rss)."""
    base = dict(jar)
    if vid and not base.get("wr_vid"):
        base["wr_vid"] = str(vid)
    rest = {k: v for k, v in base.items() if k not in ("wr_skey", "wr_rt")}
    skeys = list(dict.fromkeys(s for s in (access or base.get("wr_skey", ""), refresh) if s))
    rts = list(dict.fromkeys(r for r in (quote(refresh, safe="") if refresh else "", refresh, base.get("wr_rt", "")) if r))
    variants = []
    for sk in skeys:
        variants.append({"wr_skey": sk})
        variants += [{"wr_skey": sk, "wr_rt": rt} for rt in rts]
    variants += [{"wr_rt": rt} for rt in rts]
    out, seen = [base], {tuple(sorted(base.items()))}
    for v in variants:
        cand = {**rest, **v}
        key = tuple(sorted(cand.items()))
        if key not in seen:
            seen.add(key)
            out.append(cand)
    return out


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
        data = _json(r)
        login.uid = data.get("uid") or (data.get("data") or {}).get("uid")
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
        data = _json(r)
        inner = data.get("data") if isinstance(data.get("data"), dict) else {}
        code = data.get("logicCode", "")
        if code == "NEED_OTP":
            return {"state": "error", "msg": "微信读书要求输入验证码，暂不支持，请稍后再试"}
        if not (data.get("succeed") or inner.get("succeed")):
            return {"state": "waiting", "msg": "等待扫码"}

        def pick(*names):
            for src in (data, inner):
                for n in names:
                    if src.get(n):
                        return str(src[n])
            return ""

        vid = pick("webLoginVid", "vid", "userVid", "user_vid")
        access = pick("accessToken", "access_token", "token")
        refresh = pick("refreshToken", "refresh_token")
        jar = {c.name: c.value for c in login.client.cookies.jar}
        # Names only, never values: enough to debug a format change.
        log.info("微信读书扫码返回字段: %s；Cookie: %s", sorted(set(data) | set(inner)), sorted(jar))
        if not vid:
            return {"state": "error", "msg": "微信读书没有返回用户 ID，请刷新二维码重试"}

        for cand in _candidates(jar, vid, access, refresh):
            ok = _verify(login.client, cand)
            if not ok and cand.get("wr_rt"):
                renewed = _renew(login.client, cand)
                if renewed and _verify(login.client, renewed):
                    cand, ok = renewed, True
            if ok:
                _save(cand, vid)
                login.done = True
                log.info("微信读书登录成功（Cookie: %s）", sorted(cand))
                return {"state": "ok", "msg": "登录成功"}
        log.warning("微信读书扫码成功，但所有 Cookie 组合都没通过验证")
        return {"state": "error", "msg": "扫码成功但登录验证失败，请刷新二维码重试；多次失败请把日志发给 Claude"}


# ---- API calls ----------------------------------------------------------------

def _load() -> tuple[httpx.Client, dict, str]:
    s = session()
    if not s or not s.get("vid") or not s.get("cookies"):
        raise AuthExpired("微信读书未登录")
    return httpx.Client(timeout=30, follow_redirects=True), dict(s["cookies"]), s["vid"]


def renew() -> None:
    """Refresh wr_skey before a run; WeRead's web session otherwise times out."""
    c, cookies, vid = _load()
    with c:
        fresh = _renew(c, cookies)
        if fresh and _verify(c, fresh):
            _save(fresh, vid)
            return
        if _verify(c, cookies):
            return  # renewal refused but the session still works
    mark_expired("续期和验证都失败")
    raise AuthExpired("微信读书登录失效（续期失败）")


def _classify(c: httpx.Client, cookies: dict, code: int, what: str) -> SourceError:
    if code in QUOTA_ERRCODES:
        return RateLimited(f"微信读书限流 ({what} errCode {code})")
    if _verify(c, cookies):
        return RateLimited(f"微信读书拒绝请求，可能是限流或风控 ({what} errCode {code})")
    mark_expired(f"{what} errCode {code}")
    return AuthExpired(f"微信读书登录失效 ({what} errCode {code})")


def _link_from_review(review_id: str, book_id: str) -> str | None:
    token = review_id
    if review_id.startswith(book_id + "_"):
        token = review_id[len(book_id) + 1:]
    elif "_" in token:
        token = token.split("_")[-1]
    token = token.replace("~", "_")
    return f"https://mp.weixin.qq.com/s/{quote(token, safe='')}" if token else None


def _from_list(data: dict, book_id: str) -> list[Entry]:
    out = []
    for group in data.get("reviews") or []:
        for sub in group.get("subReviews") or []:
            review = sub.get("review") or {}
            info = review.get("mpInfo") or {}
            rid = review.get("reviewId") or sub.get("reviewId") or ""
            original = (info.get("originalId") or "").strip()
            link = (f"https://mp.weixin.qq.com/s/{quote(original.replace('~', '_'), safe='')}" if original
                    else _link_from_review(rid, book_id))
            if not link or not info.get("title"):
                continue
            out.append(Entry(
                link=link,
                title=info["title"].strip(),
                published=int(info.get("time") or review.get("createTime") or group.get("createTime") or time.time()),
                digest=(info.get("content") or review.get("content") or "").strip()[:200] or None,
                cover=info.get("pic_url") or None,
            ))
    return out


def articles(account_id: str, count: int = 5) -> list[Entry]:
    """Newest articles of one account: the list if WeRead still serves it, else the newest one."""
    c, cookies, _ = _load()
    book_id = f"MP_WXS_{account_id}"
    with c:
        if db.now() > db.get("weread_list_deprecated_until", 0):
            r = _get(c, "/web/mp/articles", cookies, {"bookId": book_id, "offset": 0})
            if r.status_code in (429, 499):
                raise RateLimited(f"微信读书限流 (HTTP {r.status_code})")
            data = _json(r)
            code = _errcode(data)
            if r.status_code == 200 and not code and "reviews" in data:
                return sorted(_from_list(data, book_id), key=lambda e: e.published, reverse=True)[:count]
            if code not in (0, -2041):
                raise _classify(c, cookies, code, "文章列表")
            # -2041 here: the list API is gone for this session; use /api/mp/cover for a week.
            db.put("weread_list_deprecated_until", db.now() + LIST_DEPRECATED_DAYS * 86400)
            log.info("微信读书文章列表接口不可用 (errCode %s)，改用最新文章接口", code)

        r = _get(c, "/api/mp/cover", cookies, {"bookId": book_id})
        if r.status_code in (429, 499):
            raise RateLimited(f"微信读书限流 (HTTP {r.status_code})")
        if r.status_code in (401, 403):
            mark_expired(f"HTTP {r.status_code}")
            raise AuthExpired(f"微信读书登录失效 (HTTP {r.status_code})")
        data = _json(r)
        if data.get("reviewId"):
            link = _link_from_review(str(data["reviewId"]).strip(), book_id)
            if not link:
                return []
            # No publish time here; the article page fills it in when the body is fetched.
            return [Entry(link=link, title=(data.get("title") or "(无标题)").strip(), published=db.now(),
                          digest=data.get("digest") or None, cover=data.get("pic") or None)]
        code = _errcode(data)
        if code:
            raise _classify(c, cookies, code, "最新文章")
        if r.status_code != 200:
            raise SourceError(f"微信读书返回 HTTP {r.status_code}")
        return []  # account never published on WeRead
