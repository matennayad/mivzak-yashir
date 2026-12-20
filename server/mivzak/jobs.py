"""Persistent edition jobs (on-demand news, daily edition).

- Every job is a row in SQLite before any work starts, so a restart never loses it.
- Idempotent creation: the same (device, client_request_id) always returns the same job.
- A single worker thread runs jobs one at a time (bounded cost, no parallel AI storms).
- On startup, jobs left 'running' by a crash go back to the queue (max 3 attempts).
- A fresh on-demand edition (younger than REUSE_SEC) is reused instead of rebuilding.
"""
from __future__ import annotations

import json
import random
import threading
import time

from .config import settings
from .db import connect, log

KINDS = {"on_demand_news": ("on_demand", ("news",)),
         "daily": ("daily", ("news", "magazine")),
         "magazine": ("daily", ("magazine",))}
MAX_ATTEMPTS = 3
REUSE_SEC = 10 * 60
DEFAULT_ON_DEMAND_SEC = 300

_wake = threading.Event()
_worker: threading.Thread | None = None
_stop = False


def _row(r) -> dict | None:
    return dict(r) if r else None


def get(job_id: str | None = None, num: int | None = None) -> dict | None:
    conn = connect()
    if num is not None:
        return _row(conn.execute("SELECT * FROM jobs WHERE num=?", (int(num),)).fetchone())
    return _row(conn.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone())


def _new_num(conn) -> int:
    for _ in range(50):
        n = random.randint(100000, 999999)
        if not conn.execute("SELECT 1 FROM jobs WHERE num=?", (n,)).fetchone():
            return n
    raise RuntimeError("no free job number")


def create(kind: str, device: str = "admin", client_request_id: str | None = None) -> tuple[dict, bool]:
    """Returns (job, created). Same device+client_request_id -> same job (no duplicate work)."""
    if kind not in KINDS:
        raise ValueError(f"unknown job kind {kind}")
    conn = connect()
    if client_request_id:
        old = conn.execute("SELECT * FROM jobs WHERE device=? AND client_request_id=?", (device, client_request_id)).fetchone()
        if old:
            return dict(old), False
    # an identical job already waiting/running for this device -> share it
    same = conn.execute("SELECT * FROM jobs WHERE kind=? AND device=? AND status IN ('queued','running') ORDER BY created_at DESC LIMIT 1",
                        (kind, device)).fetchone()
    if same and not client_request_id:
        return dict(same), False
    import uuid
    jid = uuid.uuid4().hex[:12]
    num = _new_num(conn)
    now = time.time()
    conn.execute("INSERT INTO jobs(id, num, kind, device, client_request_id, status, created_at, progress) VALUES(?,?,?,?,?,?,?,?)",
                 (jid, num, kind, device, client_request_id, "queued", now, "ממתין בתור"))
    conn.commit()
    # reuse a very fresh on-demand edition (another device asked minutes ago)
    if kind == "on_demand_news":
        row = conn.execute("SELECT id FROM editions WHERE kind='on_demand' AND status='ready' AND ready_at>? ORDER BY ready_at DESC LIMIT 1",
                           (now - REUSE_SEC,)).fetchone()
        if row:
            conn.execute("UPDATE jobs SET status='ready', started_at=?, finished_at=?, edition_id=?, progress=? WHERE id=?",
                         (now, now, row[0], "נעשה שימוש במהדורה טרייה קיימת", jid))
            conn.commit()
            log("jobs", f"job {num} reused edition {row[0]}")
            return get(jid), True
    log("jobs", f"job {num} ({kind}) queued for {device}")
    _wake.set()
    return get(jid), True


def cancel(job_id: str) -> bool:
    conn = connect()
    cur = conn.execute("UPDATE jobs SET status='cancelled', finished_at=? WHERE id=? AND status='queued'", (time.time(), job_id))
    conn.commit()
    return cur.rowcount > 0


def retry(job_id: str) -> bool:
    conn = connect()
    cur = conn.execute("UPDATE jobs SET status='queued', error=NULL, attempts=0, progress='ממתין בתור (הרצה חוזרת)' "
                       "WHERE id=? AND status IN ('failed','cancelled')", (job_id,))
    conn.commit()
    _wake.set()
    return cur.rowcount > 0


def average_duration(kind: str = "on_demand_news") -> int:
    rows = connect().execute("SELECT finished_at-started_at FROM jobs WHERE kind=? AND status='ready' AND started_at IS NOT NULL "
                             "AND finished_at-started_at>5 ORDER BY finished_at DESC LIMIT 10", (kind,)).fetchall()
    if not rows:
        return DEFAULT_ON_DEMAND_SEC
    return int(sum(r[0] for r in rows) / len(rows))


def public_status(job: dict) -> dict:
    """What the phone receives. Never claims 'ready' unless the edition exists."""
    st = {"job": job["num"], "kind": job["kind"], "status": job["status"], "progress": job.get("progress") or ""}
    now = time.time()
    if job["status"] in ("queued", "running"):
        ahead = connect().execute("SELECT COUNT(*) FROM jobs WHERE status IN ('queued','running') AND created_at<?",
                                  (job["created_at"],)).fetchone()[0]
        avg = average_duration(job["kind"])
        started = job.get("started_at") or now
        remaining = max(30, int(avg - (now - started))) + ahead * avg
        st["eta_sec"] = remaining
    if job["status"] == "ready":
        row = connect().execute("SELECT json FROM editions WHERE id=? AND status='ready'", (job["edition_id"],)).fetchone()
        if not row:
            st["status"] = "failed"
            st["error"] = "המהדורה לא נמצאה בשרת"
        else:
            ed = json.loads(row[0])
            st["edition"] = ed["no"]
            st["segments"] = ed["stats"].get("segments")
            st["bytes"] = ed["stats"].get("bytes")
    if job["status"] == "failed":
        st["error"] = "ההכנה נכשלה. אפשר לבקש שוב."
    return st


def recover() -> int:
    """After a restart: running -> queued (or failed after MAX_ATTEMPTS)."""
    conn = connect()
    n = 0
    for r in conn.execute("SELECT id, attempts FROM jobs WHERE status='running'").fetchall():
        if r["attempts"] >= MAX_ATTEMPTS:
            conn.execute("UPDATE jobs SET status='failed', error='interrupted too many times', finished_at=? WHERE id=?", (time.time(), r["id"]))
        else:
            conn.execute("UPDATE jobs SET status='queued', progress='חודש אחרי הפעלה מחדש' WHERE id=?", (r["id"],))
            n += 1
    conn.commit()
    if n:
        log("jobs", f"recovered {n} interrupted job(s)")
    return n


def _run_one(job: dict) -> None:
    from .edition import build_edition
    conn = connect()
    conn.execute("UPDATE jobs SET status='running', started_at=?, attempts=attempts+1, progress=? WHERE id=?",
                 (time.time(), "מתחיל", job["id"]))
    conn.commit()
    ed_kind, parts = KINDS[job["kind"]]

    def progress(msg: str) -> None:
        c = connect()
        c.execute("UPDATE jobs SET progress=? WHERE id=?", (msg[:200], job["id"]))
        c.commit()

    try:
        ed = build_edition(ed_kind, parts, progress)
        if not ed["stats"].get("news_articles") and not ed["stats"].get("magazine_items"):
            raise RuntimeError("edition is empty")
        conn.execute("UPDATE jobs SET status='ready', finished_at=?, edition_id=?, progress='מוכן', error=NULL WHERE id=?",
                     (time.time(), ed["id"], job["id"]))
        conn.commit()
        log("jobs", f"job {job['num']} ready: edition #{ed['no']}")
    except Exception as e:  # noqa: BLE001 - job must end in a recorded state
        attempts = conn.execute("SELECT attempts FROM jobs WHERE id=?", (job["id"],)).fetchone()[0]
        final = attempts >= MAX_ATTEMPTS or "Budget" in type(e).__name__
        conn.execute("UPDATE jobs SET status=?, error=?, progress=?, finished_at=? WHERE id=?",
                     ("failed" if final else "queued", str(e)[:500], "נכשל" if final else "ממתין לניסיון חוזר",
                      time.time() if final else None, job["id"]))
        conn.commit()
        log("jobs", f"job {job['num']} error (attempt {attempts}): {e}", "error")
        if not final:
            time.sleep(min(60, 10 * attempts))


def _loop() -> None:
    while not _stop:
        row = connect().execute("SELECT * FROM jobs WHERE status='queued' ORDER BY "
                                "CASE kind WHEN 'on_demand_news' THEN 0 ELSE 1 END, created_at LIMIT 1").fetchone()
        if row is None:
            _wake.wait(30)
            _wake.clear()
            continue
        _run_one(dict(row))


def start_worker() -> None:
    global _worker
    if _worker and _worker.is_alive():
        return
    recover()
    _worker = threading.Thread(target=_loop, name="mivzak-jobs", daemon=True)
    _worker.start()


def list_recent(limit: int = 50) -> list[dict]:
    return [dict(r) for r in connect().execute("SELECT * FROM jobs ORDER BY created_at DESC LIMIT ?", (limit,))]
