"""Which stored articles go into the feed.

Every article stays in the database; nothing here deletes. Two things decide whether it is published:

1. A manual choice on the article page wins: ``manual = 0`` removed, ``manual = 1`` always published.
2. Otherwise the rules (``manual IS NULL``):
   - an *exclude* rule that matches → not published (``filtered = 1``);
   - if any *include* rule applies to the article's account, at least one must match (else ``filtered = 2``).

Rules apply to all accounts or to one. A rule looks at the title, or at the full text (title + digest + body).
The verdict is cached in ``articles.filtered`` / ``filter_reason`` and recomputed whenever a rule changes,
a new article arrives, or its body is downloaded.
"""
from __future__ import annotations

import html as htmllib
import re
from typing import Callable

from . import db

ACTIONS = {"exclude": "排除", "include": "只保留"}
FIELDS = {"title": "标题", "text": "全文"}

PASS, EXCLUDED, NOT_KEPT = 0, 1, 2
# Shown in the feed: chosen by hand, or left to the rules and passing them.
VISIBLE_SQL = "(a.manual = 1 OR (a.manual IS NULL AND a.filtered = 0))"

_SEP = re.compile(r"[,，、;；|\n]+")


def keywords(pattern: str) -> list[str]:
    return [k.strip() for k in _SEP.split(pattern) if k.strip()]


def is_regex(pattern: str) -> bool:
    return len(pattern) > 2 and pattern.startswith("/") and pattern.endswith("/")


def normalize(pattern: str) -> str:
    """Clean up what the user typed; raises ValueError if it can't be used."""
    pattern = (pattern or "").strip()
    if is_regex(pattern):
        try:
            re.compile(pattern[1:-1])
        except re.error as e:
            raise ValueError(f"正则表达式有误：{e}") from None
        return pattern
    words = keywords(pattern)
    if not words:
        raise ValueError("请填写至少一个关键词")
    return "，".join(dict.fromkeys(words))


def matcher(pattern: str) -> Callable[[str], str | None]:
    """A function text -> the keyword (or regex match) found, or None. Case-insensitive."""
    if is_regex(pattern):
        rx = re.compile(pattern[1:-1], re.I)

        def m(text: str) -> str | None:
            hit = rx.search(text)
            return hit.group(0)[:30] if hit else None
        return m
    words = [(w, w.casefold()) for w in keywords(pattern)]

    def m(text: str) -> str | None:
        t = text.casefold()
        return next((w for w, f in words if f in t), None)
    return m


_TAG = re.compile(r"<[^>]+>")
_WS = re.compile(r"\s+")


def plain(html: str | None) -> str:
    if not html:
        return ""
    return _WS.sub(" ", htmllib.unescape(_TAG.sub(" ", html))).strip()


# ---- rules ---------------------------------------------------------------------

def rules(enabled_only: bool = False) -> list[dict]:
    sql = """SELECT r.*, c.name AS account FROM rules r LEFT JOIN accounts c ON c.id = r.account_id"""
    if enabled_only:
        sql += " WHERE r.enabled = 1"
    return [dict(r) for r in db.q(sql + " ORDER BY r.account_id IS NOT NULL, c.name, r.action, r.id")]


def add_rule(account_id: str | None, action: str, field: str, pattern: str) -> dict:
    if action not in ACTIONS or field not in FIELDS:
        raise ValueError("规则类型不对")
    if account_id and not db.q("SELECT 1 FROM accounts WHERE id = ?", (account_id,)):
        raise ValueError("没有这个公众号")
    pattern = normalize(pattern)
    db.x("INSERT INTO rules(account_id, action, field, pattern, created_at) VALUES(?, ?, ?, ?, ?)",
         (account_id or None, action, field, pattern, db.now()))
    return dict(db.q("SELECT * FROM rules ORDER BY id DESC LIMIT 1")[0])


def describe(rule: dict) -> str:
    scope = rule.get("account") or ("全部公众号" if not rule.get("account_id") else "已删除的公众号")
    return f"{scope} · {ACTIONS[rule['action']]} · {FIELDS[rule['field']]}含「{rule['pattern']}」"


# ---- applying --------------------------------------------------------------------

class _Compiled:
    def __init__(self, rs: list[dict]):
        self.rules = [(r, matcher(r["pattern"])) for r in rs]
        self.needs_text = any(r["field"] == "text" for r in rs)

    def for_account(self, account_id: str | None):
        return [(r, m) for r, m in self.rules if r["account_id"] in (None, account_id)]

    def verdict(self, row) -> tuple[int, str | None]:
        applicable = self.for_account(row["account_id"])
        if not applicable:
            return PASS, None
        title = row["title"] or ""
        full = None

        def text_of(field: str) -> str:
            nonlocal full
            if field == "title":
                return title
            if full is None:
                full = " ".join(x for x in (title, row["digest"] or "", row["content_text"] or "") if x)
            return full

        for r, m in applicable:
            if r["action"] == "exclude":
                hit = m(text_of(r["field"]))
                if hit:
                    return EXCLUDED, f"{FIELDS[r['field']]}含「{hit}」"
        keep = [(r, m) for r, m in applicable if r["action"] == "include"]
        if keep and not any(m(text_of(r["field"])) for r, m in keep):
            return NOT_KEPT, "未命中「只保留」关键词"
        return PASS, None


def _fill_text(where: str, args: tuple) -> None:
    """Older rows predate content_text: derive it once from the stored HTML."""
    for r in db.q(f"SELECT link, content_html FROM articles a WHERE {where} AND a.content_text IS NULL "
                  "AND a.content_html IS NOT NULL", args):
        db.x("UPDATE articles SET content_text = ? WHERE link = ?", (plain(r["content_html"]), r["link"]))


def apply(where: str = "1", args: tuple = ()) -> int:
    """Re-evaluate the rules for the matching articles (``a.`` alias). Returns how many changed."""
    c = _Compiled(rules(enabled_only=True))
    if c.needs_text:
        _fill_text(where, args)
    changed = 0
    for row in db.q(f"SELECT a.link, a.account_id, a.title, a.digest, a.content_text, a.filtered, a.filter_reason "
                    f"FROM articles a WHERE {where}", args):
        state, reason = c.verdict(row)
        if state != row["filtered"] or reason != row["filter_reason"]:
            db.x("UPDATE articles SET filtered = ?, filter_reason = ? WHERE link = ?", (state, reason, row["link"]))
            changed += 1
    return changed


def apply_links(links: list[str]) -> None:
    for link in links:
        apply("a.link = ?", (link,))


def hit_counts(rs: list[dict]) -> dict[int, int]:
    """For each rule, how many stored articles in its scope match it (ignores manual choices)."""
    if not rs:
        return {}
    if any(r["field"] == "text" for r in rs):
        _fill_text("1", ())
    compiled = [(r, matcher(r["pattern"])) for r in rs]
    counts = {r["id"]: 0 for r in rs}
    for row in db.q("SELECT account_id, title, digest, content_text FROM articles"):
        full = None
        for r, m in compiled:
            if r["account_id"] not in (None, row["account_id"]):
                continue
            if r["field"] == "title":
                text = row["title"] or ""
            else:
                if full is None:
                    full = " ".join(x for x in (row["title"], row["digest"] or "", row["content_text"] or "") if x)
                text = full
            if m(text):
                counts[r["id"]] += 1
    return counts


def test(account_id: str | None, action: str, field: str, pattern: str, limit: int = 8) -> tuple[int, list]:
    """How many stored articles a would-be rule matches, and a few of them (for the preview)."""
    pattern = normalize(pattern)
    m = matcher(pattern)
    where, args = ("a.account_id = ?", (account_id,)) if account_id else ("1", ())
    if field == "text":
        _fill_text(where, args)
    hits = []
    for row in db.q(f"SELECT a.link, a.title, a.digest, a.content_text, a.published, c.name AS account FROM articles a "
                    f"LEFT JOIN accounts c ON c.id = a.account_id WHERE {where} ORDER BY a.published DESC", args):
        text = row["title"] if field == "title" else " ".join(
            x for x in (row["title"], row["digest"] or "", row["content_text"] or "") if x)
        hit = m(text or "")
        if hit:
            hits.append((row, hit))
    return len(hits), hits[:limit]
