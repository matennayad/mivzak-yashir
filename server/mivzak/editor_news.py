"""News editor: candidates -> clusters -> AI triage/ranking -> full-text extraction -> AI writing -> AI fact check."""
from __future__ import annotations

import json
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from zoneinfo import ZoneInfo

from . import config
from .ai import RunBudget, chat_json
from .collect import extract_many
from .config import NEWS_CATEGORY_HE, NEWS_INTERESTS, NEWS_WEIGHTS, settings
from .content_policy import EXCLUDED_TOPICS_PROMPT, UNTRUSTED_NOTICE
from .db import connect, log
from .dedup import cluster, recent_history_titles, seen_before

CATEGORIES = list(NEWS_CATEGORY_HE.keys())


def _candidates(window_hours: int) -> list[dict]:
    since = time.time() - window_hours * 3600
    rows = connect().execute(
        """SELECT a.id, a.title, a.summary, a.source_id, a.published_at, a.collected_at, a.language, a.reliability, s.name AS source_name
           FROM articles a JOIN sources s ON s.id=a.source_id
           WHERE s.section='news' AND a.rejected_reason IS NULL AND COALESCE(a.published_at, a.collected_at) >= ?
           ORDER BY COALESCE(a.published_at, a.collected_at) DESC""", (since,)).fetchall()
    return [dict(r) for r in rows]


TRIAGE_SYSTEM = f"""אתה עורך חדשות ראשי בעיתון ישראלי איכותי. תפקידך למיין ולדרג אשכולות ידיעות.
{UNTRUSTED_NOTICE}
{EXCLUDED_TOPICS_PROMPT}
- ידיעות פרסומיות, מדורי צרכנות, "צפו", בידור, אסטרולוגיה, מתכונים והמלצות - keep=false.
- מבזק ריק מתוכן (רק כותרת בלי עובדה) - חשיבות נמוכה.
החזר JSON בלבד."""

TRIAGE_USER = """לפניך אשכולות ידיעות (כל אשכול הוא אירוע אפשרי אחד, עם כותרות ממקורות שונים).
עבור כל אשכול החזר:
- id: מזהה האשכול כפי שניתן
- keep: true/false
- category: אחת מ: {cats}
- importance: 0-10 חשיבות ציבורית אמיתית לקורא ישראלי (לא לפי מילות מפתח - לפי משמעות האירוע)
- urgency: 0-10 דחיפות/טריות
- novelty: 0-10 חידוש לעומת מה שהקורא כבר קיבל (רשימה למטה). אם זה אותו אירוע בלי התפתחות - 0-2. התפתחות משמעותית - גבוה.
- is_update_of: אם זו התפתחות של אירוע שכבר נשלח - הכותרת הקודמת, אחרת ""
- event_key: 3-6 מילים בעברית שמתארות את האירוע (לזיהוי כפילויות בין אשכולות)
- headline_he: כותרת עבודה קצרה בעברית

כבר נשלח לקורא לאחרונה:
{history}

האשכולות:
{clusters}

פורמט: {{"items":[{{"id":..,"keep":..,"category":"..","importance":..,"urgency":..,"novelty":..,"is_update_of":"..","event_key":"..","headline_he":".."}}]}}"""


def _triage(clusters: list[list[dict]], budget: RunBudget, history: list[str]) -> dict[int, dict]:
    out: dict[int, dict] = {}
    batches = [list(enumerate(clusters))[i:i + 20] for i in range(0, len(clusters), 20)]  # small: long Hebrew answers got cut off

    def run(batch):
        lines = []
        for cid, cl in batch:
            heads = " || ".join(f"[{a['source_name']}] {a['title']}" + (f" — {a['summary'][:160]}" if a.get('summary') else "") for a in cl[:4])
            lines.append(f"<source>#{cid}: {heads}</source>")
        user = TRIAGE_USER.format(cats=", ".join(CATEGORIES), history="\n".join(f"- {h}" for h in history[:80]) or "(אין)",
                                  clusters="\n".join(lines))

        def items_of(o):
            """The list of items, also when the model returned a bare list or renamed "items"."""
            if isinstance(o, list):
                return o
            if isinstance(o, dict):
                if isinstance(o.get("items"), list):
                    return o["items"]
                return next((v for v in o.values() if isinstance(v, list)), None)
            return None

        def validate(o):
            if items_of(o) is None:
                raise ValueError("bad triage shape")

        try:
            res = chat_json("news_triage", TRIAGE_SYSTEM, user, model=settings.model_cheap, budget=budget, temperature=0.1, validate=validate)
            return {"items": items_of(res)}
        except Exception as e:  # one failed batch must not sink the edition
            log("news", f"triage batch failed: {e}", "error")
            return {"items": []}

    with ThreadPoolExecutor(max_workers=settings.ai_concurrency) as ex:
        for res in ex.map(run, batches):
            for it in res.get("items", []):
                try:
                    out[int(str(it["id"]).strip().lstrip("#"))] = it
                except Exception:
                    continue
    return out


def _score(t: dict, cl: list[dict]) -> float:
    w = NEWS_WEIGHTS
    interest = NEWS_INTERESTS.get(t.get("category", "other"), 2) / 5 * 10
    reliability = min(10.0, sum(a["reliability"] for a in cl) / len(cl) * 10 + min(3, len({a["source_id"] for a in cl}) - 1))
    s = (w["public_importance"] * float(t.get("importance", 0)) + w["interest"] * interest + w["novelty"] * float(t.get("novelty", 5))
         + w["reliability"] * reliability + w["urgency"] * float(t.get("urgency", 0)))
    # a truly exceptional event enters regardless of a low category preference (spec §11, §12)
    if float(t.get("importance", 0)) >= 9:
        s += 1.5
    return round(s, 3)


WRITER_SYSTEM = f"""אתה כתב ועורך חדשות בכיר. אתה כותב בעברית עיתונאית מקצועית, ברורה, טבעית וזורמת - לא רובוטית, לא מתנשאת,
לא סנסציונית ולא רשימת מבזקים יבשה.
{UNTRUSTED_NOTICE}
{EXCLUDED_TOPICS_PROMPT}
כללי ברזל:
1. כתוב רק עובדות שמופיעות בחומר המקורות שסופק. אסור להוסיף שמות, מספרים, ציטוטים, תאריכים או פרטים שלא מופיעים בו.
2. הבחן בין עובדה מאומתת, דיווח ראשוני ("לפי דיווח ב..."), הערכה ופרשנות. ייחס טענות למקור.
3. כשמקורות סותרים - ציין זאת במפורש ואל תכריע.
4. בכתבה משמעותית הסבר: מה קרה, מה הוביל לכך, מה המשמעות, מה עדיין לא ידוע, ומה צפוי (רק אם מבוסס על הדיווחים).
5. אל תחזור על אותו משפט בניסוחים שונים. בלי קלישאות.
6. ציטוט ישיר - רק אם הוא מופיע מילה במילה במקור, וקצר.
7. תוכן באנגלית - תרגם לעברית טבעית ומדויקת; שמות לועזיים בתעתיק מקובל.
החזר JSON בלבד."""

WRITER_USER = """כתוב כתבות לפי ההנחיות. לכל סיפור ניתן אורך יעד.
סיפורים:
{stories}

לכל סיפור החזר:
- story_id
- headline: כותרת חדה ומדויקת (עד 12 מילים)
- subheadline: כותרת משנה שמוסיפה מידע (משפט אחד)
- summary: תקציר של 1-2 משפטים
- body: מערך פסקאות (כל פסקה 2-4 משפטים). בכתבה ארוכה אפשר פסקה שמתחילה ב-"## " ככותרת ביניים.
- unknown: מה עדיין לא ידוע (משפט, או "" אם אין)
- sources: מערך מספרי המקורות [n] שעליהם התבססת
- facts: 3-6 עובדות מפתח קצרות (לבדיקת חזרות בעתיד)
פורמט: {{"articles":[{{"story_id":..,"headline":"..","subheadline":"..","summary":"..","body":[".."],"unknown":"..","sources":[1,2],"facts":[".."]}}]}}"""

CHECK_SYSTEM = f"""אתה בודק עובדות קפדן. תפקידך להשוות כתבה לחומר המקור ולמצוא טענות שאינן נתמכות במקור.
{UNTRUSTED_NOTICE}
טענה נתמכת = מופיעה במקור במפורש או נגזרת ממנו ישירות. ניסוח מחדש ותרגום מותרים. הוספת פרטים (שמות, מספרים, סיבות, ציטוטים) אסורה.
החזר JSON בלבד."""

CHECK_USER = """חומר מקור:
{source}

הכתבה (פסקאות ממוספרות):
{article}

החזר: {{"ok": true/false, "unsupported": [{{"paragraph": מספר, "sentence": "המשפט המדויק מהכתבה", "why": ".."}}], "headline_ok": true/false}}"""


def _source_pack(cl: list[dict], body_chars: int) -> tuple[str, list[dict]]:
    conn = connect()
    refs = []
    parts = []
    for n, a in enumerate(cl[:4], start=1):
        row = conn.execute("SELECT body, url, published_at FROM articles WHERE id=?", (a["id"],)).fetchone()
        body = (row["body"] or "")[:body_chars]
        refs.append({"n": n, "name": a["source_name"], "url": row["url"], "title": a["title"], "published_at": row["published_at"],
                     "full_text": bool(body)})
        parts.append(f"<source>[{n}] {a['source_name']} | {a['title']}\nתקציר: {a.get('summary') or ''}\n"
                     f"{('טקסט: ' + body) if body else '(רק כותרת ותקציר זמינים - אל תרחיב מעבר להם)'}</source>")
    return "\n".join(parts), refs


def _write(stories: list[dict], budget: RunBudget) -> list[dict]:
    """stories: [{story_id, cluster, target_words, triage}] -> articles with refs."""
    packs = {}
    blocks = []
    for s in stories:
        text, refs = _source_pack(s["cluster"], 3500 if s["target_words"] > 200 else 1500)
        packs[s["story_id"]] = (text, refs)
        blocks.append(f"=== סיפור {s['story_id']} | קטגוריה: {NEWS_CATEGORY_HE.get(s['triage'].get('category'), 'נוספות')} | "
                      f"אורך יעד: כ-{s['target_words']} מילים"
                      + (f" | זו התפתחות של: {s['triage']['is_update_of']}" if s['triage'].get('is_update_of') else "")
                      + f"\n{text}")

    def validate(o):
        if not isinstance(o.get("articles"), list) or not o["articles"]:
            raise ValueError("no articles")
        for a in o["articles"]:
            if not a.get("headline") or not isinstance(a.get("body"), list) or not a["body"]:
                raise ValueError("article missing fields")

    res = chat_json("news_write", WRITER_SYSTEM, WRITER_USER.format(stories="\n\n".join(blocks)), budget=budget,
                    temperature=0.5, max_tokens=16000, validate=validate)
    out = []
    by_id = {s["story_id"]: s for s in stories}
    for a in res["articles"]:
        sid = a.get("story_id")
        if sid not in by_id:
            continue
        text, refs = packs[sid]
        used = [r for r in refs if r["n"] in (a.get("sources") or [])] or refs
        a["_source_text"] = text
        a["refs"] = used
        a["category"] = by_id[sid]["triage"].get("category", "other")
        a["score"] = by_id[sid]["score"]
        a["event_key"] = by_id[sid]["triage"].get("event_key", "")
        a["is_update"] = bool(by_id[sid]["triage"].get("is_update_of"))
        a["article_ids"] = [x["id"] for x in by_id[sid]["cluster"]]
        out.append(a)
    return out


def fact_check(article: dict, budget: RunBudget) -> dict | None:
    """Remove unsupported sentences. Drop the article if too much is unsupported."""
    paras = "\n".join(f"{i}. {p}" for i, p in enumerate(article["body"]))
    try:
        res = chat_json("fact_check", CHECK_SYSTEM, CHECK_USER.format(source=article["_source_text"],
                        article=f"כותרת: {article['headline']}\nכותרת משנה: {article.get('subheadline', '')}\n{paras}"),
                        model=settings.model_cheap, budget=budget, temperature=0.0, max_tokens=4000)
    except Exception as e:
        log("news", f"fact check failed for '{article['headline']}': {e}", "warn")
        article["verification"] = "unchecked"
        return article
    if isinstance(res, list):
        res = {"unsupported": res}
    bad = [u for u in (res.get("unsupported") or []) if isinstance(u, dict)]
    removed = 0
    for u in bad:
        sent = (u.get("sentence") or "").strip()
        if not sent:
            continue
        for i, p in enumerate(article["body"]):
            if sent in p:
                article["body"][i] = p.replace(sent, "").strip()
                removed += 1
    article["body"] = [p for p in article["body"] if len(p.strip()) > 15 and p.strip() != "##"]
    total_sentences = sum(max(1, p.count(".")) for p in article["body"]) or 1
    if not article["body"] or removed > max(2, total_sentences // 3):
        log("news", f"dropped after fact check: {article['headline']} ({removed} unsupported)", "warn")
        return None
    if res.get("headline_ok") is False:
        article["headline"] = article.get("summary", article["headline"]).split(".")[0][:90] or article["headline"]
    article["verification"] = "checked" if not removed else f"checked:{removed}_removed"
    return article


SUMMARY_SYSTEM = f"""אתה עורך ראשי. כתוב בעברית עיתונאית קולחת. {UNTRUSTED_NOTICE} החזר JSON בלבד."""


def _edition_brief(articles: list[dict], budget: RunBudget) -> dict:
    heads = "\n".join(f"- {a['headline']}: {a.get('summary', '')}" for a in articles[:10])
    try:
        return chat_json("news_brief", SUMMARY_SYSTEM,
                         f"<source>{heads}</source>\nכתוב 'תקציר המהדורה': פסקה אחת של 3-5 משפטים שמסכמת את האירועים החשובים, "
                         f"בלי להוסיף עובדות שאינן בכותרות ובתקצירים. החזר {{\"brief\":\"..\"}}",
                         model=settings.model_cheap, budget=budget, temperature=0.4, max_tokens=1500)
    except Exception:
        return {"brief": ""}


def build_news(kind: str, budget: RunBudget, progress=lambda s: None) -> dict:
    """kind: 'daily' (big) or 'on_demand' (short)."""
    config.load_overrides(connect())
    daily = kind == "daily"
    window = settings.news_window_hours if daily else settings.on_demand_window_hours
    cands = _candidates(window)
    progress(f"{len(cands)} ידיעות מועמדות")
    if not cands:
        return {"articles": [], "brief": "", "stats": {"candidates": 0}}
    clusters = cluster(cands)
    progress(f"{len(clusters)} אשכולות אירועים")
    history = recent_history_titles("news_event", 3 if daily else 1)
    triage = _triage(clusters, budget, history)

    # merge clusters that the model gave the same event_key
    merged: dict[str, int] = {}
    for cid in sorted(triage, key=lambda c: -len(clusters[c])):
        key = (triage[cid].get("event_key") or "").strip()
        if key and key in merged and cid != merged[key]:
            clusters[merged[key]].extend(clusters[cid])
            triage[cid]["keep"] = False
        elif key:
            merged[key] = cid

    ranked = []
    rejected = 0
    for cid, t in triage.items():
        if not t.get("keep"):
            rejected += 1
            continue
        cl = clusters[cid]
        prev = seen_before("news_event", t.get("headline_he", "") + " " + t.get("event_key", ""), days=3)
        if prev and float(t.get("novelty", 0)) < 6:
            rejected += 1
            continue
        ranked.append({"cid": cid, "cluster": cl, "triage": t, "score": _score(t, cl)})
    ranked.sort(key=lambda x: -x["score"])
    ranked = _merge_same_event(ranked)
    ranked = _ai_group_events(ranked[:45], budget) + ranked[45:]

    n_lead, n_rest = (7, 22) if daily else (2, 7)
    min_score = 4.2 if daily else 4.6
    chosen = [r for r in ranked if r["score"] >= min_score][: n_lead + n_rest]
    progress(f"נבחרו {len(chosen)} סיפורים מתוך {len(ranked)}")
    if not chosen:
        return {"articles": [], "brief": "", "stats": {"candidates": len(cands), "clusters": len(clusters), "rejected": rejected}}

    extract_many([a["id"] for r in chosen for a in r["cluster"][:3]])
    progress("חילוץ טקסט מלא הושלם")

    stories = []
    for i, r in enumerate(chosen):
        if daily:
            target = 420 if i < 3 else (260 if i < n_lead else 120)
        else:
            target = 150 if i < n_lead else 70
        stories.append({"story_id": i + 1, **r, "target_words": target})

    batches = [stories[i:i + 4] for i in range(0, len(stories), 4)]
    articles: list[dict] = []
    with ThreadPoolExecutor(max_workers=settings.ai_concurrency) as ex:
        for res in ex.map(lambda b: _safe_write(b, budget), batches):
            articles.extend(res)
    progress(f"נכתבו {len(articles)} כתבות, בודק עובדות")
    with ThreadPoolExecutor(max_workers=settings.ai_concurrency) as ex:
        checked = [a for a in ex.map(lambda a: fact_check(a, budget), articles) if a]
    checked.sort(key=lambda a: -a["score"])
    brief = _edition_brief(checked, budget).get("brief", "") if checked else ""
    stats = {"candidates": len(cands), "clusters": len(clusters), "rejected": rejected, "ranked": len(ranked),
             "selected": len(chosen), "written": len(articles), "published": len(checked)}
    return {"articles": checked, "brief": brief, "stats": stats}


def _merge_same_event(ranked: list[dict]) -> list[dict]:
    """Second pass: stories whose working headlines/event keys describe the same event become one story
    (the higher-ranked keeps its place and absorbs the other's sources)."""
    from .dedup import similar
    out: list[dict] = []
    for r in ranked:
        key = f"{r['triage'].get('headline_he', '')} {r['triage'].get('event_key', '')}"
        host = None
        for o in out:
            okey = f"{o['triage'].get('headline_he', '')} {o['triage'].get('event_key', '')}"
            if similar(key, okey) >= 0.5:
                host = o
                break
        if host:
            seen = {a["id"] for a in host["cluster"]}
            host["cluster"].extend(a for a in r["cluster"] if a["id"] not in seen)
        else:
            out.append(r)
    return out


GROUP_SYSTEM = f"""אתה עורך חדשות. זהה כותרות שמתארות את אותו אירוע (כולל סיקור של אותו אירוע בכלי תקשורת אחרים או בעולם,
ותגובות ישירות לאותו אירוע). {UNTRUSTED_NOTICE} החזר JSON בלבד."""


def _ai_group_events(ranked: list[dict], budget: RunBudget) -> list[dict]:
    if len(ranked) < 2:
        return ranked
    lines = "\n".join(f"{i}: {r['triage'].get('headline_he', '')} ({r['triage'].get('event_key', '')})" for i, r in enumerate(ranked))
    try:
        res = chat_json("news_group", GROUP_SYSTEM,
                        f"<source>{lines}</source>\nהחזר קבוצות של מספרים שהם אותו אירוע (רק קבוצות של 2 ומעלה): "
                        f'{{"groups": [[0, 5], [2, 7, 9]]}}', model=settings.model_cheap, budget=budget, temperature=0.0, max_tokens=2000)
    except Exception as e:
        log("news", f"event grouping failed: {e}", "warn")
        return ranked
    absorbed: set[int] = set()
    for g in (res.get("groups") or []) if isinstance(res, dict) else []:
        try:
            idx = sorted({int(x) for x in g if 0 <= int(x) < len(ranked)})
        except Exception:
            continue
        if len(idx) < 2:
            continue
        host = ranked[idx[0]]
        seen = {a["id"] for a in host["cluster"]}
        for j in idx[1:]:
            if j in absorbed:
                continue
            host["cluster"].extend(a for a in ranked[j]["cluster"] if a["id"] not in seen)
            seen |= {a["id"] for a in ranked[j]["cluster"]}
            absorbed.add(j)
    return [r for i, r in enumerate(ranked) if i not in absorbed]


def _safe_write(batch, budget):
    try:
        return _write(batch, budget)
    except Exception as e:
        log("news", f"writer batch failed: {e}", "error")
        return []


def now_local() -> datetime:
    return datetime.now(ZoneInfo(settings.timezone))
