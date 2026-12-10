"""Settings, all from environment variables (see .env.example)."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from zoneinfo import ZoneInfo


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


def _int(name: str, default: int) -> int:
    try:
        return int(_env(name, str(default)))
    except ValueError:
        return default


@dataclass
class Settings:
    data_dir: str = field(default_factory=lambda: _env("DATA_DIR", "/data"))
    port: int = field(default_factory=lambda: _int("PORT", 8001))
    tz: ZoneInfo = field(default_factory=lambda: ZoneInfo(_env("TZ", "Asia/Hong_Kong") or "Asia/Hong_Kong"))

    # Public feeds live under /feed/<FEED_KEY>/…; everything else is local-only.
    feed_key: str = field(default_factory=lambda: _env("FEED_KEY"))
    public_base_url: str = field(default_factory=lambda: _env("PUBLIC_BASE_URL").rstrip("/"))
    feed_size: int = field(default_factory=lambda: _int("FEED_SIZE", 50))

    # Optional admin page over the internet, behind Cloudflare Access (see README)
    admin_host: str = field(default_factory=lambda: _env("ADMIN_HOST").lower())
    cf_access_team: str = field(default_factory=lambda: _env("CF_ACCESS_TEAM_DOMAIN").removeprefix("https://").rstrip("/"))
    cf_access_aud: str = field(default_factory=lambda: _env("CF_ACCESS_AUD"))
    admin_emails: list[str] = field(default_factory=lambda: [e.strip().lower() for e in _env("ADMIN_EMAILS").split(",") if e.strip()])

    # When to poll article lists (local time, comma separated) and how gently.
    fetch_times: list[str] = field(default_factory=lambda: [t.strip() for t in _env("FETCH_TIMES", "14:30").split(",") if t.strip()])
    jitter_minutes: int = field(default_factory=lambda: _int("JITTER_MINUTES", 20))
    account_delay: tuple[int, int] = (30, 90)      # seconds between two accounts
    article_delay: tuple[int, int] = (5, 15)       # seconds between two article pages
    page_size: int = field(default_factory=lambda: _int("PAGE_SIZE", 5))  # newest N per account, one page only
    cooldown_hours: int = field(default_factory=lambda: _int("COOLDOWN_HOURS", 6))   # after "freq control"
    cooldown_max_hours: int = 48

    # Email alerts (SMTP over SSL, e.g. Gmail with an app password)
    smtp_host: str = field(default_factory=lambda: _env("SMTP_HOST", "smtp.gmail.com"))
    smtp_port: int = field(default_factory=lambda: _int("SMTP_PORT", 465))
    smtp_user: str = field(default_factory=lambda: _env("SMTP_USER"))
    smtp_password: str = field(default_factory=lambda: _env("SMTP_PASSWORD"))
    notify_to: str = field(default_factory=lambda: _env("NOTIFY_TO"))

    @property
    def db_path(self) -> str:
        return os.path.join(self.data_dir, "wxrss.db")

    def feed_url(self, name: str) -> str:
        base = self.public_base_url or f"http://localhost:{self.port}"
        return f"{base}/feed/{self.feed_key}/{name}"


settings = Settings()
