"""Daily schedule: the big edition starts at 12:30 Asia/Jerusalem (DST handled by zoneinfo)
so it is ready around 13:00. If the server was down at that time, the run is made up on start
(same day, until 20:00). Collection also runs every 30 minutes so on-demand jobs start warm."""
from __future__ import annotations

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger

from .config import settings
from .db import connect, kv_get, kv_set, log
from . import jobs

TZ = ZoneInfo(settings.timezone)
_sched: BackgroundScheduler | None = None


def _today() -> str:
    return datetime.now(TZ).strftime("%Y-%m-%d")


def run_daily(reason: str = "schedule") -> dict:
    job, created = jobs.create("daily", device="scheduler", client_request_id=f"daily-{_today()}")
    kv_set("last_daily_trigger", {"date": _today(), "reason": reason, "job": job["num"]})
    log("scheduler", f"daily edition job {job['num']} ({'new' if created else 'existing'}) - {reason}")
    return job


def _collect() -> None:
    from .collect import collect_all
    try:
        collect_all(run="collect:periodic")
    except Exception as e:  # noqa: BLE001
        log("scheduler", f"periodic collect failed: {e}", "error")


def next_daily_run() -> datetime:
    now = datetime.now(TZ)
    t = now.replace(hour=settings.daily_prepare_hour, minute=settings.daily_prepare_minute, second=0, microsecond=0)
    return t if t > now else t + timedelta(days=1)


def _catch_up() -> None:
    now = datetime.now(TZ)
    start = now.replace(hour=settings.daily_prepare_hour, minute=settings.daily_prepare_minute, second=0, microsecond=0)
    if start <= now <= now.replace(hour=20, minute=0) and (kv_get("last_daily_trigger") or {}).get("date") != _today():
        run_daily("catch-up after restart")


def start() -> BackgroundScheduler:
    global _sched
    if _sched:
        return _sched
    _sched = BackgroundScheduler(timezone=TZ)
    _sched.add_job(run_daily, CronTrigger(hour=settings.daily_prepare_hour, minute=settings.daily_prepare_minute, timezone=TZ),
                   id="daily", misfire_grace_time=3600, coalesce=True, max_instances=1)
    _sched.add_job(_collect, "interval", minutes=30, id="collect", max_instances=1, coalesce=True,
                   next_run_time=datetime.now(TZ) + timedelta(seconds=20))
    _sched.start()
    _catch_up()
    return _sched
