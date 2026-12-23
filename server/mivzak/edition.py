"""Edition assembly, storage and the transmission cache (segments + tone WAVs)."""
from __future__ import annotations

import json
import time
import uuid
from datetime import datetime
from zoneinfo import ZoneInfo

from . import fasttone, wire
from .ai import RunBudget
from .config import NEWS_CATEGORY_HE, settings
from .db import connect, kv_get, kv_set, log
from .dedup import remember

HE_DAYS = ["שני", "שלישי", "רביעי", "חמישי", "שישי", "שבת", "ראשון"]
HE_MONTHS = ["ינואר", "פברואר", "מרץ", "אפריל", "מאי", "יוני", "יולי", "אוגוסט", "ספטמבר", "אוקטובר", "נובמבר", "דצמבר"]


def he_date(dt: datetime) -> str:
    return f"יום {HE_DAYS[dt.weekday()]}, {dt.day} ב{HE_MONTHS[dt.month - 1]} {dt.year}"


def _words(paras: list[str]) -> int:
    return sum(len(p.split()) for p in paras)


def reading_minutes(words: int) -> int:
    return max(1, round(words / 200))


def _next_no() -> int:
    n = int(kv_get("edition_counter", 1000)) + 1
    kv_set("edition_counter", n)
    return n


def _news_items(articles: list[dict], prefix: str) -> list[dict]:
    out = []
    for i, a in enumerate(articles):
        w = _words(a["body"])
        out.append({
            "id": f"{prefix}n{i + 1}",
            "cat": a.get("category", "other"),
            "catHe": NEWS_CATEGORY_HE.get(a.get("category", "other"), "נוספות"),
            "h": a["headline"],
            "sh": a.get("subheadline", ""),
            "sum": a.get("summary", ""),
            "body": a["body"],
            "unk": a.get("unknown", ""),
            "src": [{"n": r.get("name"), "u": r.get("url"), "t": r.get("published_at")} for r in a.get("refs", [])],
            "upd": a.get("is_update", False),
            "w": w,
            "rt": reading_minutes(w),
            "ver": a.get("verification", ""),
        })
    return out


def _magazine_sections(mag: dict, prefix: str) -> list[dict]:
    from .editor_magazine import SECTIONS_HE
    order = ["feature", "unbelievable", "viral", "aviation", "invention", "did_you_know", "jokes", "on_this_day"]
    out = []
    for key in order:
        items = mag.get("sections", {}).get(key)
        if not items:
            continue
        conv = []
        for i, it in enumerate(items):
            iid = f"{prefix}m{key[:3]}{i + 1}"
            if key in ("feature", "unbelievable", "viral", "aviation", "invention"):
                w = _words(it["body"])
                conv.append({"id": iid, "h": it["headline"], "sh": it.get("subheadline", ""), "body": it["body"], "w": w,
                             "rt": reading_minutes(w), "src": [{"n": r.get("name"), "u": r.get("url")} for r in it.get("refs", [])],
                             "ver": it.get("verification", "")})
            elif key == "did_you_know":
                conv.append({"id": iid, "h": it["fact"], "body": [it.get("explanation", "")],
                             "src": [{"n": r.get("name"), "u": r.get("url")} for r in it.get("refs", [])]})
            elif key == "jokes":
                conv.append({"id": iid, "h": "", "body": it["text"].splitlines(), "src": [{"n": r.get("name"), "u": r.get("url")} for r in it.get("refs", [])]})
            elif key == "on_this_day":
                conv.append({"id": iid, "h": it.get("title", ""), "year": it.get("year"), "body": [it.get("text", "")],
                             "src": [{"n": r.get("name"), "u": r.get("url")} for r in it.get("refs", [])]})
        out.append({"key": key, "title": SECTIONS_HE[key], "items": conv})
    return out


def assemble(kind: str, news: dict | None, magazine: dict | None) -> dict:
    tz = ZoneInfo(settings.timezone)
    now = datetime.now(tz)
    no = _next_no()
    prefix = f"{no}-"
    ed = {
        "v": wire.PROTOCOL_VERSION,
        "no": no,
        "id": f"{'D' if kind == 'daily' else 'Q'}{now:%Y%m%d%H%M}",
        "kind": kind,
        "created": int(time.time()),
        "date": he_date(now),
        "title": "המהדורה היומית" if kind == "daily" else "עדכון חדשות",
    }
    if news is not None:
        items = _news_items(news.get("articles", []), prefix)
        ed["news"] = {"brief": news.get("brief", ""), "articles": items}
    if magazine is not None:
        issue = int(kv_get("magazine_issue", 0)) + 1
        secs = _magazine_sections(magazine, prefix)
        if secs:
            kv_set("magazine_issue", issue)
            ed["magazine"] = {"issue": issue, "name": "מחוץ לכותרות", "sections": secs}
    total_words = sum(a["w"] for a in ed.get("news", {}).get("articles", [])) + \
        sum(_words(it["body"]) for s in ed.get("magazine", {}).get("sections", []) for it in s["items"])
    ed["stats"] = {
        "news_articles": len(ed.get("news", {}).get("articles", [])),
        "magazine_items": sum(len(s["items"]) for s in ed.get("magazine", {}).get("sections", [])),
        "sections": len(ed.get("magazine", {}).get("sections", [])),
        "words": total_words,
        "reading_minutes": reading_minutes(total_words),
    }
    return ed


def _segment_stats(ed: dict) -> None:
    segs = wire.build_segments(ed)
    ed["stats"]["no"] = ed["no"]
    ed["stats"]["segments"] = len(segs)
    ed["stats"]["bytes"] = sum(len(s.to_bytes()) for s in segs)
    sym = 120
    ed["stats"]["est_transfer_sec"] = round(sum(
        fasttone.duration_seconds(len(fasttone.PRE) + 64 * -(-len(fasttone.bytes_to_symbols(s.to_bytes())) // fasttone.DATA), sym)
        for s in segs))


def resave(ed: dict) -> None:
    """Store an edited edition (admin removed an item). History is not touched."""
    _segment_stats(ed)
    conn = connect()
    conn.execute("UPDATE editions SET json=?, stats=? WHERE id=?",
                 (json.dumps(ed, ensure_ascii=False), json.dumps(ed["stats"], ensure_ascii=False), ed["id"]))
    conn.commit()


def save(ed: dict, raw_news: dict | None, raw_mag: dict | None) -> None:
    _segment_stats(ed)
    conn = connect()
    conn.execute("INSERT OR REPLACE INTO editions(id, kind, status, created_at, ready_at, json, stats) VALUES(?,?,?,?,?,?,?)",
                 (ed["id"], ed["kind"], "ready", ed["created"], time.time(), json.dumps(ed, ensure_ascii=False),
                  json.dumps(ed["stats"], ensure_ascii=False)))
    conn.commit()
    # remember what was published (repeat prevention)
    for a in (raw_news or {}).get("articles", []):
        remember("news_event", a["headline"], " ; ".join(a.get("facts") or []) + " " + a.get("event_key", ""), ed["id"])
        for aid in a.get("article_ids", []):
            conn.execute("UPDATE articles SET editions=json_insert(COALESCE(editions,'[]'),'$[#]',?) WHERE id=?", (ed["id"], aid))
    for key, items in (raw_mag or {}).get("sections", {}).items():
        for it in items:
            if key in ("feature", "unbelievable", "viral", "aviation", "invention"):
                remember("aviation" if key == "aviation" else "magazine_story", it["headline"], " ; ".join(it.get("facts") or []), ed["id"])
                for aid in it.get("article_ids", []):
                    remember("magazine_story", connect().execute("SELECT title FROM articles WHERE id=?", (aid,)).fetchone()[0], "", ed["id"])
            elif key == "did_you_know":
                remember("fact", it["fact"], it.get("explanation", ""), ed["id"])
            elif key == "jokes":
                remember("joke", it["original"], it["text"], ed["id"])
                for aid in it.get("article_ids", []):
                    conn.execute("UPDATE articles SET editions=json_insert(COALESCE(editions,'[]'),'$[#]',?) WHERE id=?", (ed["id"], aid))
            elif key == "on_this_day":
                remember("history_event", f"{it.get('year')} {it.get('title')}", it.get("text", ""), ed["id"])
    conn.commit()
    log("edition", f"saved {ed['id']} #{ed['no']}: {ed['stats']}")


def load(edition_id: str) -> dict | None:
    row = connect().execute("SELECT json FROM editions WHERE id=? AND status='ready'", (edition_id,)).fetchone()
    return json.loads(row[0]) if row else None


def latest(kind: str) -> dict | None:
    row = connect().execute("SELECT json FROM editions WHERE kind=? AND status='ready' ORDER BY created_at DESC LIMIT 1", (kind,)).fetchone()
    return json.loads(row[0]) if row else None


def by_no(no: int) -> dict | None:
    for row in connect().execute("SELECT json FROM editions WHERE status='ready' ORDER BY created_at DESC LIMIT 60"):
        ed = json.loads(row[0])
        if int(ed["no"]) == int(no):
            return ed
    return None


def segments_for(ed: dict, part: str = "all") -> list[wire.Segment]:
    """part: all | news | magazine. The manifest is always included first."""
    segs = wire.build_segments(ed)
    if part == "news":
        return [s for s in segs if s.part in (wire.PART_MANIFEST, wire.PART_NEWS)]
    if part == "magazine":
        return [s for s in segs if s.part in (wire.PART_MANIFEST, wire.PART_MAGAZINE)]
    return segs


def build_edition(kind: str, parts: tuple[str, ...] = ("news", "magazine"), progress=lambda s: None) -> dict:
    from .collect import collect_all
    from .editor_magazine import build_magazine
    from .editor_news import build_news

    budget = RunBudget(settings.ai_max_calls_per_run)
    sections = ["news"] if parts == ("news",) else ["news", "magazine", "jokes", "history"]
    progress("אוסף תוכן מהמקורות")
    collect_all(sections=sections, run=f"collect:{kind}")
    news = build_news(kind, budget, progress) if "news" in parts else None
    mag = None
    if "magazine" in parts:
        try:
            mag = build_magazine(budget, progress)
        except Exception as e:
            log("edition", f"magazine failed: {e}", "error")
            mag = {"sections": {}, "stats": {"error": str(e)}}
    ed = assemble(kind, news, mag)
    ed["stats"]["pipeline"] = {"news": (news or {}).get("stats"), "magazine": (mag or {}).get("stats"), "ai_calls": budget.calls}
    save(ed, news, mag)
    return ed


def new_id() -> str:
    return uuid.uuid4().hex[:10]
