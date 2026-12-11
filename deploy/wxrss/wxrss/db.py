"""SQLite storage: one file, one process, no ORM."""
from __future__ import annotations

import json
import os
import sqlite3
import threading
import time
from typing import Any

from .config import settings

SCHEMA = """
CREATE TABLE IF NOT EXISTS kv (
    key   TEXT PRIMARY KEY,
    value TEXT
);
CREATE TABLE IF NOT EXISTS accounts (
    id            TEXT PRIMARY KEY,   -- the number inside __biz (= WeRead bookId without "MP_WXS_")
    biz           TEXT NOT NULL,      -- base64 __biz, also the 公众号后台 fakeid
    name          TEXT NOT NULL,
    avatar        TEXT,
    enabled       INTEGER NOT NULL DEFAULT 1,
    added_at      INTEGER NOT NULL,
    last_fetch_at INTEGER,
    last_ok_at    INTEGER,
    last_source   TEXT,
    last_error    TEXT
);
CREATE TABLE IF NOT EXISTS articles (
    link          TEXT PRIMARY KEY,   -- mp.weixin.qq.com article link
    account_id    TEXT,
    title         TEXT NOT NULL,
    digest        TEXT,
    cover         TEXT,
    author        TEXT,
    published     INTEGER NOT NULL,   -- unix seconds
    source        TEXT,               -- weread / mp / link
    content_html  TEXT,
    content_state INTEGER NOT NULL DEFAULT 0,  -- 0 pending, 1 ok, 2 gave up
    fail_count    INTEGER NOT NULL DEFAULT 0,
    created_at    INTEGER NOT NULL,
    content_text  TEXT,               -- body as plain text, for full-text rules and search
    manual        INTEGER,            -- NULL follow the rules, 0 removed by hand, 1 always publish
    filtered      INTEGER NOT NULL DEFAULT 0,  -- rules verdict: 0 pass, 1 excluded, 2 no include rule matched
    filter_reason TEXT
);
CREATE TABLE IF NOT EXISTS rules (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    account_id TEXT,                  -- NULL = every account
    action     TEXT NOT NULL,         -- exclude / include
    field      TEXT NOT NULL,         -- title / text (title + digest + body)
    pattern    TEXT NOT NULL,         -- keywords separated by commas, or /regex/
    enabled    INTEGER NOT NULL DEFAULT 1,
    created_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_articles_pub ON articles(published DESC);
CREATE INDEX IF NOT EXISTS idx_articles_acct ON articles(account_id, published DESC);
"""

# Columns added after the first release; older databases get them on start.
MIGRATIONS = {
    "articles": [
        ("content_text", "TEXT"),
        ("manual", "INTEGER"),
        ("filtered", "INTEGER NOT NULL DEFAULT 0"),
        ("filter_reason", "TEXT"),
    ],
}


def _migrate(c: sqlite3.Connection) -> None:
    for table, cols in MIGRATIONS.items():
        have = {r["name"] for r in c.execute(f"PRAGMA table_info({table})")}
        for name, decl in cols:
            if name not in have:
                c.execute(f"ALTER TABLE {table} ADD COLUMN {name} {decl}")

_lock = threading.RLock()
_conn: sqlite3.Connection | None = None


def conn() -> sqlite3.Connection:
    global _conn
    with _lock:
        if _conn is None:
            os.makedirs(os.path.dirname(settings.db_path), exist_ok=True)
            c = sqlite3.connect(settings.db_path, check_same_thread=False, isolation_level=None)
            c.row_factory = sqlite3.Row
            c.execute("PRAGMA journal_mode=WAL")
            c.executescript(SCHEMA)
            _migrate(c)
            _conn = c
        return _conn


def q(sql: str, args: tuple = ()) -> list[sqlite3.Row]:
    with _lock:
        return conn().execute(sql, args).fetchall()


def x(sql: str, args: tuple = ()) -> int:
    with _lock:
        return conn().execute(sql, args).rowcount


# ---- key/value state -------------------------------------------------------

def get(key: str, default: Any = None) -> Any:
    rows = q("SELECT value FROM kv WHERE key = ?", (key,))
    if not rows or rows[0]["value"] is None:
        return default
    return json.loads(rows[0]["value"])


def put(key: str, value: Any) -> None:
    x("INSERT INTO kv(key, value) VALUES(?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
      (key, json.dumps(value, ensure_ascii=False)))


def now() -> int:
    return int(time.time())
