"""Admin over the phone line: the same actions as the web admin's main page, for the owner's phone.

The app sends "88<op2>[args]#" (see line.py); every answer is one small control segment
{"t": "admin", "op": <name>, "ok": bool, "msg": <Hebrew line for the screen>, ...}.
Only a logged-in device with role 'admin' gets here (line.is_admin).
"""
from __future__ import annotations

import threading
import time
from datetime import datetime
from zoneinfo import ZoneInfo

from . import edition as editions
from . import jobs
from .config import settings
from .db import connect, log

TZ = ZoneInfo(settings.timezone)
STATUS_HE = {"queued": "בתור", "running": "רצה", "ready": "מוכנה", "failed": "נכשלה", "cancelled": "בוטלה"}
KIND_HE = {"daily": "מהדורה יומית", "on_demand_news": "חדשות לפי דרישה"}


def _t(ts) -> str:
    return datetime.fromtimestamp(ts, TZ).strftime("%d/%m %H:%M") if ts else ""


def _devices() -> list[dict]:
    return [dict(r) for r in connect().execute("SELECT id, role, label, enabled, last_seen FROM devices ORDER BY created_at")]


def status() -> dict:
    from .ai import usage_summary
    from .scheduler import next_daily_run
    conn = connect()
    last = editions.latest("daily")
    usage = usage_summary()
    bad = [r["name"] for r in conn.execute("SELECT name FROM sources WHERE enabled=1 AND fail_streak>0 ORDER BY fail_streak DESC LIMIT 5")]
    n_ok = conn.execute("SELECT COUNT(*) FROM sources WHERE enabled=1 AND fail_streak=0").fetchone()[0]
    recent = [{"num": j["num"], "kind": KIND_HE.get(j["kind"], j["kind"]), "status": STATUS_HE.get(j["status"], j["status"]),
               "at": _t(j["created_at"]), "progress": (j["progress"] or "")[:60], "error": (j["error"] or "")[:80]}
              for j in jobs.list_recent(5)]
    errors = [{"at": _t(r["ts"]), "msg": r["message"][:90]}
              for r in conn.execute("SELECT ts, message FROM run_log WHERE level='error' ORDER BY ts DESC LIMIT 3")]
    return {"ok": True, "next_daily": next_daily_run().strftime("%d/%m %H:%M"),
            "last_daily": {"no": last["no"], "date": last["date"]} if last else None,
            "ai_today": usage["today_usd"], "ai_month": usage["month_usd"],
            "ai_day_budget": usage["daily_budget"], "ai_month_budget": usage["monthly_budget"],
            "sources_ok": n_ok, "sources_bad": bad, "jobs": recent, "errors": errors,
            "devices": len(_devices())}


def handle(op: str, args: str, device: str | None) -> dict:
    out = _handle(op, args)
    out = {"t": "admin", "op": op, **out}
    log("admin", f"line admin {op}{args[:4]} by {device}: {'ok' if out.get('ok') else out.get('msg', '')}")
    return out


def _handle(op: str, args: str) -> dict:
    stamp = f"line-{int(time.time())}"
    if op == "01":
        return status()
    if op == "02":
        job, created = jobs.create("daily", device="admin", client_request_id=stamp)
        return {"ok": True, "job": job["num"], "msg": f"המהדורה היומית בהכנה (בקשה {job['num']})"}
    if op == "03":
        job, created = jobs.create("on_demand_news", device="admin", client_request_id=stamp)
        return {"ok": True, "job": job["num"], "msg": f"החדשות בהכנה (בקשה {job['num']})"}
    if op == "04":
        from .collect import collect_all
        threading.Thread(target=collect_all, kwargs={"run": "collect:admin", "force": True}, daemon=True).start()
        return {"ok": True, "msg": "האיסוף מהמקורות התחיל"}
    if op == "05":
        failed = [j for j in jobs.list_recent(20) if j["status"] in ("failed", "cancelled")]
        if not failed:
            return {"ok": False, "msg": "אין הכנה שנכשלה"}
        jobs.retry(failed[0]["id"])
        return {"ok": True, "job": failed[0]["num"], "msg": f"בקשה {failed[0]['num']} רצה שוב"}
    if op == "10":
        return {"ok": True, "devices": [{"n": i + 1, "id": d["id"], "label": d["label"] or "", "admin": d["role"] == "admin",
                                         "on": bool(d["enabled"]), "seen": _t(d["last_seen"])} for i, d in enumerate(_devices())]}
    if op == "11":
        from .line import new_friend_device
        name, code = new_friend_device()
        return {"ok": True, "id": name, "code": code, "msg": f"נוצר קוד מכשיר חדש: {name}"}
    if op in ("12", "13"):
        devs = _devices()
        if len(args) != 2 or not args.isdigit() or not 1 <= int(args) <= len(devs):
            return {"ok": False, "msg": "מכשיר לא נמצא"}
        d = devs[int(args) - 1]
        if d["role"] == "admin" and op == "12":
            return {"ok": False, "msg": "אי אפשר להשבית את מכשיר הניהול"}
        conn = connect()
        conn.execute("UPDATE devices SET enabled=? WHERE id=?", (1 if op == "13" else 0, d["id"]))
        conn.commit()
        return {"ok": True, "msg": f"{d['id']} {'הופעל' if op == '13' else 'הושבת'}"}
    return {"ok": False, "msg": "פעולת ניהול לא מוכרת"}
