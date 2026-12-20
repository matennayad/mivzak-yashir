"""HTTP server: phone-line gateway (/yemot), protected API (/api), admin UI (/admin), health."""
from __future__ import annotations

import html
import json
import os
import secrets
import threading
import time
from datetime import datetime
from zoneinfo import ZoneInfo

from fastapi import Depends, FastAPI, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, PlainTextResponse, RedirectResponse, Response
from fastapi.security import HTTPBasic, HTTPBasicCredentials

from . import edition as editions
from . import jobs, line, wire
from .ai import usage_summary
from .config import MAGAZINE_WEIGHTS, NEWS_WEIGHTS, settings
from .db import connect, kv_get, kv_set, log
from .sources import seed_sources

TZ = ZoneInfo(settings.timezone)
import logging
from contextlib import asynccontextmanager


@asynccontextmanager
async def lifespan(_app):
    _startup()
    yield


def _startup() -> None:
    seed_sources()
    if os.environ.get("MIVZAK_NO_BACKGROUND") != "1":
        jobs.start_worker()
        from . import scheduler
        scheduler.start()
        from . import yemot_check
        yemot_check.run_in_background()
    if not settings.admin_password:
        log("app", "ADMIN_PASSWORD is not set: the admin UI is disabled", "warning")


class _NoQueryInAccessLog(logging.Filter):
    """Yemot passes the path secret (k=) and caller details in the query: keep only the path in the access log."""

    def filter(self, record: logging.LogRecord) -> bool:
        args = record.args
        if isinstance(args, tuple) and len(args) >= 3 and isinstance(args[2], str) and "?" in args[2]:
            record.args = args[:2] + (args[2].split("?", 1)[0],) + args[3:]
        return True


logging.getLogger("uvicorn.access").addFilter(_NoQueryInAccessLog())

app = FastAPI(title="Mivzak Yashir", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
basic = HTTPBasic()


# ------------------------------------------------------------------ health + line
@app.get("/health")
def health() -> dict:
    connect().execute("SELECT 1").fetchone()
    return {"ok": True, "time": datetime.now(TZ).isoformat(timespec="seconds")}


@app.api_route("/yemot", methods=["GET", "POST"], response_class=PlainTextResponse)
async def yemot(request: Request) -> str:
    params = dict(request.query_params)
    if request.method == "POST":
        try:
            params.update({k: str(v) for k, v in (await request.form()).items()})
        except Exception:  # noqa: BLE001
            pass
    expected = os.environ.get("YEMOT_PATH_SECRET", "")
    if expected and not secrets.compare_digest(params.get("k", ""), expected):
        raise HTTPException(403)
    return line.handle(params)


# ------------------------------------------------------------------ protected API (tests, tools)
def api_auth(request: Request) -> None:
    tok = request.headers.get("authorization", "").removeprefix("Bearer ").strip()
    if not settings.line_secret or not secrets.compare_digest(tok, settings.line_secret):
        raise HTTPException(401)


@app.post("/api/jobs", dependencies=[Depends(api_auth)])
def api_create_job(kind: str = "on_demand_news", device: str = "api", client_request_id: str | None = None) -> dict:
    job, created = jobs.create(kind, device, client_request_id)
    return {"created": created, **jobs.public_status(job)}


@app.get("/api/jobs/{num}", dependencies=[Depends(api_auth)])
def api_job(num: int) -> dict:
    job = jobs.get(num=num)
    if not job:
        raise HTTPException(404)
    return jobs.public_status(job)


@app.get("/api/editions/{no}/segments/{idx}", dependencies=[Depends(api_auth)])
def api_segment(no: int, idx: int, audio: int = 0) -> Response:
    ed = editions.by_no(no)
    if not ed:
        raise HTTPException(404)
    segs = wire.build_segments(ed)
    if not 0 <= idx < len(segs):
        raise HTTPException(404)
    data = segs[idx].to_bytes()
    if audio:
        from . import fasttone
        return Response(fasttone.encode_bytes_wav(data, line.SYM), media_type="audio/wav")
    return Response(data, media_type="application/octet-stream")


# ------------------------------------------------------------------ admin
def admin(creds: HTTPBasicCredentials = Depends(basic)) -> str:
    ok_user = secrets.compare_digest(creds.username, settings.admin_user)
    ok_pass = bool(settings.admin_password) and secrets.compare_digest(creds.password, settings.admin_password)
    if not (ok_user and ok_pass):
        time.sleep(0.5)
        raise HTTPException(401, headers={"WWW-Authenticate": "Basic"})
    return creds.username


CSS = """body{font-family:Heebo,Assistant,Arial,sans-serif;background:#F5F7FA;color:#17212F;margin:0}
header{background:#16304E;color:#fff;padding:14px 22px;display:flex;gap:18px;align-items:center}
header a{color:#cfe0ff;text-decoration:none}main{padding:18px 22px;max-width:1300px}
section{background:#fff;border:1px solid #E2E8F0;border-radius:12px;padding:14px 18px;margin-bottom:16px}
h1{font-size:20px;margin:0}h2{font-size:17px;margin:0 0 10px}table{border-collapse:collapse;width:100%;font-size:13px}
td,th{border-bottom:1px solid #E2E8F0;padding:5px 6px;text-align:right;vertical-align:top}th{color:#64748B;font-weight:600}
.ok{color:#16834A}.warn{color:#C98512}.err{color:#C24141}button,input[type=submit]{background:#2563EB;color:#fff;border:0;
border-radius:8px;padding:5px 10px;cursor:pointer}input,select{padding:4px;border:1px solid #E2E8F0;border-radius:6px}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:10px}.card{background:#F5F7FA;border-radius:10px;padding:10px}
.card b{display:block;font-size:20px}form.inline{display:inline}.muted{color:#64748B}article{border-top:1px solid #E2E8F0;padding:10px 0}"""


def page(title: str, body: str) -> HTMLResponse:
    return HTMLResponse(f"""<!doctype html><html lang="he" dir="rtl"><head><meta charset="utf-8"><title>{title}</title>
<meta name="viewport" content="width=device-width,initial-scale=1"><style>{CSS}</style></head><body>
<header><h1>מבזק ישיר · ניהול</h1><a href="/admin">לוח בקרה</a><a href="/admin/sources">מקורות</a><a href="/admin/editions">מהדורות</a>
<a href="/admin/settings">הגדרות</a><a href="/admin/log">יומן</a></header><main>{body}</main></body></html>""")


e = html.escape


def ts(t) -> str:
    return datetime.fromtimestamp(t, TZ).strftime("%d/%m %H:%M") if t else "—"


@app.get("/admin", response_class=HTMLResponse)
def admin_home(_: str = Depends(admin)) -> HTMLResponse:
    from .scheduler import next_daily_run
    conn = connect()
    since = time.time() - 86400
    n_art = conn.execute("SELECT COUNT(*) FROM articles WHERE collected_at>?", (since,)).fetchone()[0]
    n_rej = conn.execute("SELECT COUNT(*) FROM articles WHERE collected_at>? AND rejected_reason IS NOT NULL", (since,)).fetchone()[0]
    src_ok = conn.execute("SELECT COUNT(*) FROM sources WHERE enabled=1 AND fail_streak=0").fetchone()[0]
    src_bad = conn.execute("SELECT COUNT(*) FROM sources WHERE enabled=1 AND fail_streak>0").fetchone()[0]
    last = editions.latest("daily")
    usage = usage_summary()
    cards = [("מהדורה יומית הבאה", next_daily_run().strftime("%d/%m %H:%M")),
             ("מהדורה יומית אחרונה", f"#{last['no']} · {last['date']}" if last else "אין"),
             ("ידיעות שנאספו (24 ש׳)", f"{n_art} ({n_rej} נפסלו)"), ("מקורות תקינים / בתקלה", f"{src_ok} / {src_bad}"),
             ("עלות AI היום", f"${usage['today_usd']} מתוך ${usage['daily_budget']}"),
             ("עלות AI החודש", f"${usage['month_usd']} מתוך ${usage['monthly_budget']}")]
    grid = "".join(f"<div class=card><span class=muted>{e(k)}</span><b>{e(str(v))}</b></div>" for k, v in cards)
    job_rows = "".join(
        f"<tr><td>{j['num']}</td><td>{e(j['kind'])}</td><td>{e(j['device'] or '')}</td><td class={'ok' if j['status']=='ready' else 'err' if j['status']=='failed' else 'warn'}>{e(j['status'])}</td>"
        f"<td>{e(j['progress'] or '')}</td><td>{ts(j['created_at'])}</td><td>{int((j['finished_at'] or time.time())-(j['started_at'] or j['created_at']))} ש׳</td>"
        f"<td>{e((j['error'] or '')[:120])}</td><td>{'<form class=inline method=post action=/admin/jobs/'+j['id']+'/retry><button>הרץ שוב</button></form>' if j['status'] in ('failed','cancelled') else ''}</td></tr>"
        for j in jobs.list_recent(25))
    tx_rows = "".join(f"<tr><td>{ts(r['ts'])}</td><td>{e(r['device'] or '')}</td><td>{e(r['command'] or '')}</td><td>{r['chunks_sent']}</td>"
                      f"<td>{r['bytes_sent']}</td><td class={'ok' if r['ok'] else 'warn'}>{e(r['note'] or '')}</td></tr>"
                      for r in conn.execute("SELECT * FROM transmissions ORDER BY ts DESC LIMIT 20"))
    ai_rows = "".join(f"<tr><td>{e(r['task'])}</td><td>{e(r['model'])}</td><td>{r['n']}</td><td>{r['pt'] or 0}</td><td>{r['ct'] or 0}</td>"
                      f"<td>${(r['c'] or 0):.4f}</td><td>{r['fails']}</td></tr>" for r in usage["by_task"])
    errs = "".join(f"<tr><td>{ts(r['ts'])}</td><td>{e(r['run'])}</td><td>{e(r['message'][:200])}</td></tr>"
                   for r in conn.execute("SELECT * FROM run_log WHERE level='error' ORDER BY ts DESC LIMIT 12"))
    return page("לוח בקרה", f"""<section><div class=grid>{grid}</div></section>
<section><h2>הפעלה ידנית</h2>
<form class=inline method=post action=/admin/run/daily><button>הכן מהדורה יומית עכשיו</button></form>
<form class=inline method=post action=/admin/run/on_demand><button>הכן חדשות לפי דרישה</button></form>
<form class=inline method=post action=/admin/run/collect><button>אסוף מהמקורות עכשיו</button></form></section>
<section><h2>משימות</h2><table><tr><th>מספר</th><th>סוג</th><th>מכשיר</th><th>מצב</th><th>התקדמות</th><th>נוצרה</th><th>משך</th><th>שגיאה</th><th></th></tr>{job_rows}</table></section>
<section><h2>היסטוריית שידור בקו</h2><table><tr><th>זמן</th><th>מכשיר</th><th>פקודה</th><th>מקטעים</th><th>בתים</th><th>סיום</th></tr>{tx_rows}</table></section>
<section><h2>שימוש ב-AI (24 שעות)</h2><table><tr><th>משימה</th><th>מודל</th><th>קריאות</th><th>טוקנים נכנסים</th><th>יוצאים</th><th>עלות</th><th>כשלים</th></tr>{ai_rows}</table></section>
<section><h2>שגיאות אחרונות</h2><table>{errs}</table></section>""")


@app.post("/admin/run/{what}")
def admin_run(what: str, _: str = Depends(admin)) -> RedirectResponse:
    if what == "daily":
        jobs.create("daily", device="admin", client_request_id=f"admin-{int(time.time())}")
    elif what == "on_demand":
        jobs.create("on_demand_news", device="admin", client_request_id=f"admin-{int(time.time())}")
    elif what == "collect":
        from .collect import collect_all
        threading.Thread(target=collect_all, kwargs={"run": "collect:admin", "force": True}, daemon=True).start()
    return RedirectResponse("/admin", 303)


@app.post("/admin/jobs/{job_id}/retry")
def admin_retry(job_id: str, _: str = Depends(admin)) -> RedirectResponse:
    jobs.retry(job_id)
    return RedirectResponse("/admin", 303)


@app.get("/admin/sources", response_class=HTMLResponse)
def admin_sources(_: str = Depends(admin)) -> HTMLResponse:
    rows = ""
    for s in connect().execute("SELECT * FROM sources ORDER BY section, id"):
        state = "ok" if s["fail_streak"] == 0 and s["last_success"] else "err" if s["fail_streak"] else "muted"
        rows += (f"<tr><td>{e(s['id'])}</td><td>{e(s['name'])}</td><td>{e(s['section'])}</td><td class={state}>{'פעיל' if s['enabled'] else 'מושבת'}</td>"
                 f"<td>{ts(s['last_success'])}</td><td>{s['items_collected']}</td><td>{int(s['avg_response_ms'] or 0)}</td>"
                 f"<td class=err>{e((s['last_error'] or '')[:90])}</td><td><form class=inline method=post action=/admin/sources/{e(s['id'])}/toggle>"
                 f"<button>{'השבת' if s['enabled'] else 'הפעל'}</button></form></td></tr>")
    return page("מקורות", f"""<section><h2>מקורות</h2><table><tr><th>מזהה</th><th>שם</th><th>מדור</th><th>מצב</th><th>הצלחה אחרונה</th>
<th>פריטים</th><th>זמן תגובה (ms)</th><th>שגיאה</th><th></th></tr>{rows}</table></section>
<section><h2>הוספת מקור RSS</h2><form method=post action=/admin/sources/add>מזהה <input name=id required pattern="[a-z0-9_]+">
שם <input name=name required> כתובת RSS <input name=url type=url required size=40> מדור <select name=section>
<option value=news>חדשות</option><option value=magazine>מגזין</option></select> שפה <select name=language><option>he</option><option>en</option></select>
קטגוריות <input name=categories value="israel"> <input type=submit value="הוסף"></form></section>""")


@app.post("/admin/sources/{sid}/toggle")
def admin_toggle(sid: str, _: str = Depends(admin)) -> RedirectResponse:
    conn = connect()
    conn.execute("UPDATE sources SET enabled=1-enabled, fail_streak=0 WHERE id=?", (sid,))
    conn.commit()
    return RedirectResponse("/admin/sources", 303)


@app.post("/admin/sources/add")
def admin_add_source(id: str = Form(...), name: str = Form(...), url: str = Form(...), section: str = Form(...),
                     language: str = Form("he"), categories: str = Form(""), _: str = Depends(admin)) -> RedirectResponse:
    if not url.startswith(("http://", "https://")) or section not in ("news", "magazine"):
        raise HTTPException(400)
    conn = connect()
    conn.execute("INSERT OR REPLACE INTO sources(id,name,url,kind,section,categories,language,reliability) VALUES(?,?,?,?,?,?,?,0.6)",
                 (id, name, url, "rss", section, json.dumps([c.strip() for c in categories.split(",") if c.strip()]), language))
    conn.commit()
    log("admin", f"source added {id} {url}")
    return RedirectResponse("/admin/sources", 303)


@app.get("/admin/editions", response_class=HTMLResponse)
def admin_editions(_: str = Depends(admin)) -> HTMLResponse:
    rows = "".join(
        f"<tr><td><a href=/admin/editions/{e(r['id'])}>#{json.loads(r['stats'] or '{}').get('no', '')}{e(r['id'])}</a></td><td>{e(r['kind'])}</td>"
        f"<td>{e(r['status'])}</td><td>{ts(r['created_at'])}</td><td>{e(_stats_line(r['stats']))}</td></tr>"
        for r in connect().execute("SELECT id, kind, status, created_at, stats FROM editions ORDER BY created_at DESC LIMIT 40"))
    return page("מהדורות", f"<section><h2>מהדורות</h2><table><tr><th>מהדורה</th><th>סוג</th><th>מצב</th><th>נוצרה</th><th>נתונים</th></tr>{rows}</table></section>")


def _stats_line(stats: str | None) -> str:
    s = json.loads(stats or "{}")
    return (f"{s.get('news_articles', 0)} כתבות · {s.get('magazine_items', 0)} פריטי מגזין · {s.get('words', 0)} מילים · "
            f"{s.get('segments', 0)} מקטעים · {s.get('bytes', 0)} בתים · שידור משוער {s.get('est_transfer_sec', 0)} ש׳")


@app.get("/admin/editions/{eid}", response_class=HTMLResponse)
def admin_edition(eid: str, _: str = Depends(admin)) -> HTMLResponse:
    ed = editions.load(eid)
    if not ed:
        raise HTTPException(404)
    body = f"<section><h2>{e(ed['title'])} · #{ed['no']} · {e(ed['date'])}</h2><p class=muted>{e(_stats_line(json.dumps(ed['stats'])))}</p>"
    if ed.get("brief"):
        body += f"<p><b>{e(ed['brief'].get('title', ''))}</b> {e(ed['brief'].get('summary', ''))}</p>"
    body += "<h2>חדשות</h2>"
    for a in (ed.get("news") or {}).get("articles", []):
        src = " · ".join(f"<a href='{e(x['u'])}' target=_blank rel=noopener>{e(x['n'])}</a>" for x in a.get("src", []))
        body += (f"<article><b>{e(a['h'])}</b> <span class=muted>[{e(a.get('catHe', ''))}] {a.get('w', 0)} מילים</span>"
                 f"<form class=inline method=post action=/admin/editions/{e(eid)}/remove/{e(a['id'])}><button>הסר מהמהדורה</button></form>"
                 f"<p>{'</p><p>'.join(e(p) for p in a.get('body', []))}</p><p class=muted>מקורות: {src}</p></article>")
    for sec in (ed.get("magazine") or {}).get("sections", []):
        body += f"<h2>{e(sec['title'])}</h2>"
        for it in sec.get("items", []):
            body += (f"<article><b>{e(it.get('h', ''))}</b><form class=inline method=post action=/admin/editions/{e(eid)}/remove/{e(it['id'])}>"
                     f"<button>הסר</button></form><p>{'</p><p>'.join(e(p) for p in it.get('body', []))}</p></article>")
    return page("תצוגה מקדימה", body + "</section>")


@app.post("/admin/editions/{eid}/remove/{item_id}")
def admin_remove(eid: str, item_id: str, _: str = Depends(admin)) -> RedirectResponse:
    ed = editions.load(eid)
    if not ed:
        raise HTTPException(404)
    if ed.get("news"):
        ed["news"]["articles"] = [a for a in ed["news"]["articles"] if a["id"] != item_id]
    for sec in (ed.get("magazine") or {}).get("sections", []):
        sec["items"] = [i for i in sec["items"] if i["id"] != item_id]
    ed["rev"] = ed.get("rev", 0) + 1  # new audio file names, phones re-download the changed edition
    editions.resave(ed)
    log("admin", f"removed {item_id} from edition {eid}")
    return RedirectResponse(f"/admin/editions/{eid}", 303)


@app.get("/admin/settings", response_class=HTMLResponse)
def admin_settings(_: str = Depends(admin)) -> HTMLResponse:
    nw = kv_get("news_weights") or NEWS_WEIGHTS
    mw = kv_get("magazine_weights") or MAGAZINE_WEIGHTS
    names = {"public_importance": "חשיבות ציבורית", "interest": "התאמה לתחומי עניין", "novelty": "חדשנות", "reliability": "אמינות",
             "urgency": "דחיפות", "curiosity": "סקרנות", "taste": "התאמה לטעם", "depth": "עומק", "originality": "מקוריות"}
    f1 = "".join(f"<label>{names[k]} <input name={k} type=number step=0.05 min=0 max=1 value={v}></label> " for k, v in nw.items())
    f2 = "".join(f"<label>{names[k]} <input name={k} type=number step=0.05 min=0 max=1 value={v}></label> " for k, v in mw.items())
    devs = "".join(f"<tr><td>{e(d['id'])}</td><td>{'פעיל' if d['enabled'] else 'מושבת'}</td><td>{e(d['phones'] or '')}</td><td>{ts(d['last_seen'])}</td>"
                   f"<td>{'ניהול' if d['role'] == 'admin' else 'רגיל'} <form class=inline method=post action=/admin/devices/{e(d['id'])}/role>"
                   f"<button>{'הפוך לרגיל' if d['role'] == 'admin' else 'הפוך למנהל'}</button></form></td></tr>"
                   for d in connect().execute("SELECT * FROM devices ORDER BY created_at"))
    return page("הגדרות", f"""<section><h2>משקלי דירוג חדשות</h2><form method=post action=/admin/weights/news>{f1}<input type=submit value=שמור></form></section>
<section><h2>משקלי דירוג מגזין</h2><form method=post action=/admin/weights/magazine>{f2}<input type=submit value=שמור></form></section>
<section><h2>מכשירים מורשים לקו</h2><table><tr><th>שם</th><th>מצב</th><th>מספרי טלפון מורשים</th><th>נראה לאחרונה</th><th>הרשאה</th></tr>{devs}</table>
<form method=post action=/admin/devices>שם <input name=device_id required pattern="[A-Za-z0-9_-]+"> קוד מכשיר (6-12 ספרות)
<input name=key required pattern="[0-9]{{6,12}}"> מספרי טלפון (לא חובה, מופרדים בפסיק) <input name=phones> <input type=submit value="הוסף מכשיר"></form>
<p class=muted>את אותו קוד מכשיר מזינים באפליקציה, בהגדרות התקשורת. השרת שומר רק תמצית מוצפנת של הקוד.</p></section>""")


@app.post("/admin/weights/{which}")
async def admin_weights(which: str, request: Request, _: str = Depends(admin)) -> RedirectResponse:
    base = NEWS_WEIGHTS if which == "news" else MAGAZINE_WEIGHTS
    form = await request.form()
    vals = {k: max(0.0, min(1.0, float(form.get(k, v)))) for k, v in base.items()}
    total = sum(vals.values()) or 1
    kv_set(f"{which}_weights", {k: round(v / total, 3) for k, v in vals.items()})
    return RedirectResponse("/admin/settings", 303)


@app.post("/admin/devices")
def admin_device(device_id: str = Form(...), key: str = Form(...), phones: str = Form(""), _: str = Depends(admin)) -> RedirectResponse:
    line.add_device(device_id, key, [p.strip() for p in phones.split(",") if p.strip()])
    log("admin", f"device {device_id} added")
    return RedirectResponse("/admin/settings", 303)


@app.post("/admin/devices/{device_id}/role")
def admin_device_role(device_id: str, _: str = Depends(admin)) -> RedirectResponse:
    conn = connect()
    conn.execute("UPDATE devices SET role=CASE role WHEN 'admin' THEN 'user' ELSE 'admin' END WHERE id=?", (device_id,))
    conn.commit()
    log("admin", f"device {device_id} role toggled")
    return RedirectResponse("/admin/settings", 303)


@app.get("/admin/log", response_class=HTMLResponse)
def admin_log(_: str = Depends(admin)) -> HTMLResponse:
    rows = "".join(f"<tr><td>{ts(r['ts'])}</td><td>{e(r['run'])}</td><td class={'err' if r['level']=='error' else ''}>{e(r['level'])}</td><td>{e(r['message'][:300])}</td></tr>"
                   for r in connect().execute("SELECT * FROM run_log ORDER BY ts DESC LIMIT 300"))
    return page("יומן", f"<section><h2>יומן</h2><table>{rows}</table></section>")
