from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

MAX_SEEN = 3000


class State:
    """Remembers what has already been delivered, persisted as JSON in the repo."""

    def __init__(self, path: str | Path):
        self.path = Path(path)
        data = {}
        if self.path.exists():
            data = json.loads(self.path.read_text(encoding="utf-8") or "{}")
        last = data.get("last_run")
        self.last_run: datetime | None = datetime.fromisoformat(last) if last else None
        self.seen: list[str] = list(data.get("seen", []))
        self._seen_set = set(self.seen)
        # source name -> last time it was fetched successfully
        self.source_ok: dict[str, datetime] = {
            k: datetime.fromisoformat(v) for k, v in (data.get("source_ok") or {}).items()
        }

    def is_seen(self, uid: str) -> bool:
        return uid in self._seen_set

    def mark(self, uids: list[str]) -> None:
        for uid in uids:
            if uid not in self._seen_set:
                self.seen.append(uid)
                self._seen_set.add(uid)
        self.seen = self.seen[-MAX_SEEN:]
        self._seen_set = set(self.seen)

    def save(self, run_time: datetime) -> None:
        self.last_run = run_time
        self.path.parent.mkdir(parents=True, exist_ok=True)
        data = {
            "last_run": run_time.isoformat(),
            "source_ok": {k: v.isoformat() for k, v in sorted(self.source_ok.items())},
            "seen": self.seen,
        }
        self.path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
