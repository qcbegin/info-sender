from __future__ import annotations

import logging
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml


# RSSHub routes whose posts are short and untitled (the "title" is just the text again)
SOCIAL_ROUTES = ("weibo/", "xiaohongshu/")
ENV_REF = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}")
log = logging.getLogger("info_sender")


@dataclass
class FeedConfig:
    name: str
    url: str
    group: str = "未分组"
    fulltext: bool = False
    max_items: int | None = None
    # Social-media style: merge one author's posts of a day into one feed-style entry, no titles
    daily_merge: bool = False


@dataclass
class GmailConfig:
    enabled: bool = True
    label: str = "Newsletter/Kindle"
    done_label: str = "Kindle/Sent"
    archive: bool = True


@dataclass
class Config:
    title: str
    timezone: str
    max_items: int
    default_window_hours: int
    feeds: list[FeedConfig]
    gmail: GmailConfig
    # Secrets from the environment
    gmail_address: str | None = field(default=None, repr=False)
    gmail_app_password: str | None = field(default=None, repr=False)
    kindle_email: str | None = field(default=None, repr=False)


def load_config(path: str | Path) -> Config:
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    delivery = data.get("delivery", {})
    rsshub_base = os.environ.get("RSSHUB_BASE", "http://localhost:1200").rstrip("/")

    feeds: list[FeedConfig] = []
    for raw in data.get("feeds", []) or []:
        route = raw.get("rsshub") or ""
        if "rsshub" in raw:
            url = rsshub_base + "/" + raw["rsshub"].lstrip("/")
        elif "url" in raw:
            # ${VAR} in a url is read from the environment (e.g. a key kept in GitHub Secrets)
            missing = [v for v in ENV_REF.findall(raw["url"]) if not os.environ.get(v)]
            if missing:
                log.warning("feed %r skipped: environment variable %s not set", raw.get("name"), ", ".join(missing))
                continue
            url = ENV_REF.sub(lambda m: os.environ[m.group(1)], raw["url"])
        else:
            raise ValueError(f"feed {raw.get('name')!r} needs either 'rsshub' or 'url'")
        feeds.append(
            FeedConfig(
                name=raw["name"],
                url=url,
                group=raw.get("group", "未分组"),
                fulltext=bool(raw.get("fulltext", False)),
                max_items=raw.get("max_items"),
                daily_merge=bool(raw.get("daily_merge", route.lstrip("/").startswith(SOCIAL_ROUTES))),
            )
        )

    g = data.get("gmail", {}) or {}
    gmail = GmailConfig(
        enabled=bool(g.get("enabled", True)),
        label=g.get("label", "Newsletter/Kindle"),
        done_label=g.get("done_label", "Kindle/Sent"),
        archive=bool(g.get("archive", True)),
    )

    return Config(
        title=delivery.get("title", "每日简报"),
        timezone=delivery.get("timezone", "Europe/Lisbon"),
        max_items=int(delivery.get("max_items", 10)),
        default_window_hours=int(delivery.get("default_window_hours", 24)),
        feeds=feeds,
        gmail=gmail,
        gmail_address=os.environ.get("GMAIL_ADDRESS") or None,
        gmail_app_password=os.environ.get("GMAIL_APP_PASSWORD") or None,
        kindle_email=os.environ.get("KINDLE_EMAIL") or None,
    )
