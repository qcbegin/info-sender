"""每天在 DIGEST_TIME（DIGEST_TZ 时区）运行一次 run.sh。

用法：
  python scheduler.py            常驻，定时运行（容器默认）
  python scheduler.py run [...]  立即手动运行一次，参数透传给 info_sender（如 --dry-run --since-hours 48）

电脑关机/休眠错过了当天的时间：容器下次启动时补跑一次。
"""

from __future__ import annotations

import os
import subprocess
import sys
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

RUN = ["/app/run.sh"]
LAST = Path("/data/last_scheduled_run")
TZ = ZoneInfo(os.environ.get("DIGEST_TZ") or "Europe/Lisbon")
HOUR, MINUTE = (int(x) for x in (os.environ.get("DIGEST_TIME") or "16:47").split(":"))


def log(msg: str) -> None:
    print(f"[scheduler {datetime.now(TZ):%Y-%m-%d %H:%M}] {msg}", flush=True)


def today_slot(now: datetime) -> datetime:
    return now.replace(hour=HOUR, minute=MINUTE, second=0, microsecond=0)


def last_run_day() -> date | None:
    try:
        return date.fromisoformat(LAST.read_text().strip())
    except (OSError, ValueError):
        return None


def run_scheduled() -> None:
    day = datetime.now(TZ).date()
    log("开始定时运行")
    code = subprocess.call(RUN)
    log(f"结束，退出码 {code}")
    # 失败也记为已运行：失败的来源下次会自动补发，不在同一天反复重试
    LAST.parent.mkdir(parents=True, exist_ok=True)
    LAST.write_text(day.isoformat())


def loop() -> None:
    log(f"每天 {HOUR:02d}:{MINUTE:02d}（{TZ.key}）运行")
    while True:
        now = datetime.now(TZ)
        slot = today_slot(now)
        if now >= slot and last_run_day() != now.date():
            run_scheduled()  # 到点了，或者错过了今天的时间（刚开机）
            continue
        nxt = slot if now < slot else today_slot(now + timedelta(days=1))
        # 分段睡，电脑休眠醒来后能及时发现错过的时间
        time.sleep(min(300, max(1, (nxt - now).total_seconds())))


def main() -> None:
    if len(sys.argv) > 1 and sys.argv[1] == "run":
        sys.exit(subprocess.call(RUN + sys.argv[2:]))
    loop()


if __name__ == "__main__":
    main()
