"""What actually runs: adding accounts, polling lists gently, fetching bodies."""
from __future__ import annotations

import logging
import os
import random
import threading
import time
from datetime import datetime, timedelta

import httpx

from . import content, db, filters, mp, notify, weread
from .base import AuthExpired, Entry, RateLimited, SourceError, biz_to_id
from .config import settings

log = logging.getLogger("wxrss")

SOURCES = {"weread": weread, "mp": mp}
SOURCE_NAMES = {"weread": "微信读书", "mp": "公众号后台", "content": "文章正文"}
# WeRead first: it does not spend the 公众号后台 quota. SOURCE_ORDER=mp,weread to swap.
ORDER = [s for s in (x.strip() for x in os.environ.get("SOURCE_ORDER", "weread,mp").split(",")) if s in SOURCES] or ["weread", "mp"]

_run_lock = threading.Lock()
_stop = threading.Event()


# ---- cooldowns ---------------------------------------------------------------

def cooldown(name: str) -> dict:
    return db.get(f"cooldown:{name}", {"until": 0, "level": 0})


def cooling(name: str) -> bool:
    return cooldown(name)["until"] > db.now()


def _rate_limited(name: str, why: str) -> None:
    cd = cooldown(name)
    level = cd["level"] + 1
    hours = min(settings.cooldown_hours * 2 ** (level - 1), settings.cooldown_max_hours)
    db.put(f"cooldown:{name}", {"until": db.now() + hours * 3600, "level": level, "why": why})
    log.warning("%s 被限流，暂停 %s 小时: %s", SOURCE_NAMES[name], hours, why)
    if hours >= 24:
        notify.send(f"cooldown:{name}", f"{SOURCE_NAMES[name]}连续被限流",
                    f"{SOURCE_NAMES[name]}又被限流了，已自动暂停 {hours} 小时，期间不会再请求。\n原因：{why}\n\n"
                    "不用操作，到时间会自动恢复。如果经常这样，可以减少订阅的公众号或减少每天抓取的次数（FETCH_TIMES）。")


def _ok(name: str) -> None:
    if cooldown(name)["level"]:
        db.put(f"cooldown:{name}", {"until": 0, "level": 0})


def _expired(name: str, why: str) -> None:
    log.warning("%s 登录失效: %s", SOURCE_NAMES[name], why)
    notify.send(f"expired:{name}", f"{SOURCE_NAMES[name]}登录已失效，请重新扫码",
                f"{SOURCE_NAMES[name]}的登录失效了（{why}）。\n\n"
                f"在那台电脑上打开 http://localhost:{settings.port} ，点「{SOURCE_NAMES[name]}扫码登录」重新扫一次即可。\n"
                "在此之前会自动改用另一个数据源（如果它还有效）。")


def logged_in(name: str) -> bool:
    return SOURCES[name].logged_in()


# ---- storing -----------------------------------------------------------------

def upsert_account(biz: str, name: str, avatar: str | None = None) -> dict:
    account_id = biz_to_id(biz)
    db.x("""INSERT INTO accounts(id, biz, name, avatar, added_at) VALUES(?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET name = excluded.name, avatar = COALESCE(excluded.avatar, accounts.avatar),
            enabled = 1""", (account_id, biz, name, avatar, db.now()))
    return dict(db.q("SELECT * FROM accounts WHERE id = ?", (account_id,))[0])


def store(account_id: str, entries: list[Entry], source: str) -> int:
    new: list[str] = []
    for e in entries:
        if db.q("SELECT 1 FROM articles WHERE link = ?", (e.link,)):
            continue
        # The two sources give different links for the same article; match on title + date too.
        if db.q("SELECT 1 FROM articles WHERE account_id = ? AND title = ? AND ABS(published - ?) < 3 * 86400",
                (account_id, e.title, e.published)):
            continue
        db.x("""INSERT INTO articles(link, account_id, title, digest, cover, author, published, source, created_at)
                VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?)""",
             (e.link, account_id, e.title, e.digest, e.cover, e.author, e.published, source, db.now()))
        new.append(e.link)
    filters.apply_links(new)
    return len(new)


# ---- adding accounts -------------------------------------------------------------

def add_by_link(url: str) -> dict:
    """Add the account behind an article link and import that article. No login needed."""
    url = url.strip()
    if "mp.weixin.qq.com/s" not in url:
        raise ValueError("请贴 mp.weixin.qq.com/s 开头的公众号文章链接")
    with httpx.Client() as c:
        page = content.fetch(c, url)
    if not page.biz:
        raise ValueError("没能从这篇文章里找到公众号信息（__biz）")
    acct = upsert_account(page.biz, page.account_name or "未命名公众号")
    if not db.q("SELECT 1 FROM articles WHERE link = ?", (url,)):
        db.x("""INSERT INTO articles(link, account_id, title, author, published, source, content_html, content_text,
                content_state, created_at) VALUES(?, ?, ?, ?, ?, 'link', ?, ?, 1, ?)""",
             (url, acct["id"], page.title or "(无标题)", page.author, page.published or db.now(), page.html,
              filters.plain(page.html), db.now()))
        filters.apply_links([url])
    log.info("已添加公众号 %s（来自文章链接）", acct["name"])
    return acct


# ---- polling ----------------------------------------------------------------------

def fetch_account(acct: dict) -> str:
    """Try each source in order; returns a one-line result."""
    tried = []
    for name in ORDER:
        src = SOURCES[name]
        if not src.logged_in():
            tried.append(f"{SOURCE_NAMES[name]}未登录")
            continue
        if cooling(name):
            tried.append(f"{SOURCE_NAMES[name]}冷却中")
            continue
        try:
            key = acct["id"] if name == "weread" else acct["biz"]
            entries = src.articles(key, settings.page_size)
        except RateLimited as e:
            _rate_limited(name, str(e))
            tried.append(str(e))
            continue
        except AuthExpired as e:
            _expired(name, str(e))
            tried.append(str(e))
            continue
        except (SourceError, httpx.HTTPError, ValueError) as e:
            tried.append(f"{SOURCE_NAMES[name]}: {e}"[:200])
            continue
        _ok(name)
        new = store(acct["id"], entries, name)
        db.x("UPDATE accounts SET last_fetch_at = ?, last_ok_at = ?, last_source = ?, last_error = NULL WHERE id = ?",
             (db.now(), db.now(), name, acct["id"]))
        return f"{acct['name']}: {SOURCE_NAMES[name]} {len(entries)} 篇，新增 {new}"
    err = "；".join(tried) or "没有可用的数据源"
    db.x("UPDATE accounts SET last_fetch_at = ?, last_error = ? WHERE id = ?", (db.now(), err, acct["id"]))
    return f"{acct['name']}: 失败（{err}）"


def fetch_bodies(limit: int = 40) -> None:
    if cooling("content"):
        log.info("文章正文抓取冷却中，跳过")
        return
    # Skip articles that won't be published anyway: removed by hand, or already excluded by a rule
    # (more text can only add exclude hits). They get fetched later if that changes.
    rows = db.q("""SELECT link FROM articles WHERE content_state = 0 AND fail_count < 3
                   AND COALESCE(manual, CASE WHEN filtered = 1 THEN 0 ELSE 1 END) = 1
                   ORDER BY published DESC LIMIT ?""", (limit,))
    with httpx.Client() as c:
        for i, r in enumerate(rows):
            if _stop.is_set():
                return
            if i:
                time.sleep(random.uniform(*settings.article_delay))
            link = r["link"]
            try:
                page = content.fetch(c, link)
            except content.Blocked as e:
                _rate_limited("content", f"微信要求验证（{e}）")
                return
            except content.Gone:
                db.x("UPDATE articles SET content_state = 2 WHERE link = ?", (link,))
                continue
            except (httpx.HTTPError, ValueError) as e:
                log.info("正文抓取失败 %s: %s", link, e)
                db.x("""UPDATE articles SET fail_count = fail_count + 1,
                        content_state = CASE WHEN fail_count + 1 >= 3 THEN 2 ELSE 0 END WHERE link = ?""", (link,))
                continue
            _ok("content")
            # The page's own timestamp beats the list's (WeRead's newest-article API has none).
            db.x("""UPDATE articles SET content_html = ?, content_text = ?, content_state = 1,
                    author = COALESCE(author, ?), published = COALESCE(?, published) WHERE link = ?""",
                 (page.html, filters.plain(page.html), page.author, page.published, link))
            filters.apply_links([link])
    if rows:
        log.info("正文抓取完成 %d 篇", len(rows))


def run(reason: str = "定时") -> list[str]:
    """One full pass. Never runs twice at once."""
    if not _run_lock.acquire(blocking=False):
        return ["已经有一次抓取在进行中"]
    try:
        log.info("开始抓取（%s）", reason)
        db.put("last_run", {"at": db.now(), "reason": reason, "results": []})
        if weread.logged_in():
            try:
                weread.renew()
            except AuthExpired as e:
                _expired("weread", str(e))
            except (SourceError, httpx.HTTPError, ValueError) as e:
                log.warning("微信读书续期失败: %s", e)
        if not any(SOURCES[n].logged_in() for n in ORDER):
            notify.send("no-login", "公众号抓取没有可用的登录",
                        f"微信读书和公众号后台都没有登录，文章列表无法更新。\n请打开 http://localhost:{settings.port} 扫码登录。")
        accounts = [dict(a) for a in db.q("SELECT * FROM accounts WHERE enabled = 1")]
        random.shuffle(accounts)
        results = []
        for i, acct in enumerate(accounts):
            if _stop.is_set():
                break
            if i:
                time.sleep(random.uniform(*settings.account_delay))
            res = fetch_account(acct)
            log.info(res)
            results.append(res)
        fetch_bodies()
        db.put("last_run", {"at": db.now(), "reason": reason, "results": results, "done": True})
        return results
    finally:
        _run_lock.release()


def running() -> bool:
    return _run_lock.locked()


# ---- schedule ------------------------------------------------------------------------

def next_run_after(now: datetime) -> datetime:
    candidates = []
    for t in settings.fetch_times:
        hh, mm = (int(x) for x in t.split(":"))
        for days in (0, 1):
            dt = (now + timedelta(days=days)).replace(hour=hh, minute=mm, second=0, microsecond=0)
            dt += timedelta(minutes=random.uniform(0, settings.jitter_minutes))
            if dt > now:
                candidates.append(dt)
    return min(candidates)


def scheduler() -> None:
    nxt = next_run_after(datetime.now(settings.tz))
    db.put("next_run", int(nxt.timestamp()))
    log.info("下次定时抓取: %s", nxt.strftime("%Y-%m-%d %H:%M"))
    while not _stop.wait(30):
        if datetime.now(settings.tz) >= nxt:
            try:
                run("定时")
            except Exception:  # noqa: BLE001 - keep the scheduler alive
                log.exception("定时抓取出错")
            nxt = next_run_after(datetime.now(settings.tz))
            db.put("next_run", int(nxt.timestamp()))
            log.info("下次定时抓取: %s", nxt.strftime("%Y-%m-%d %H:%M"))
