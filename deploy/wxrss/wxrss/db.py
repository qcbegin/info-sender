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
    created_at    INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_articles_pub ON articles(published DESC);
CREATE INDEX IF NOT EXISTS idx_articles_acct ON articles(account_id, published DESC);
"""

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
