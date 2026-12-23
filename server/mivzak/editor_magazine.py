"""Magazine editor - "מחוץ לכותרות". Separate ranking from news: story quality, curiosity and depth matter most.

Sections (spec §19): feature, unbelievable, viral, did_you_know, aviation, invention, jokes, on_this_day.
An empty section is omitted - never filled with weak or invented content.
"""
from __future__ import annotations

import re
import time
from concurrent.futures import ThreadPoolExecutor

from .ai import RunBudget, chat_json, listed
from .collect import extract_many
from .config import MAGAZINE_INTERESTS, MAGAZINE_WEIGHTS, settings
from .content_policy import EXCLUDED_TOPICS_PROMPT, JOKES_POLICY_PROMPT, UNTRUSTED_NOTICE
from .db import connect, log
from .dedup import recent_history_titles, seen_before, similar
from .editor_news import fact_check

SECTIONS_HE = {
    "feature": "כתבת היום",
    "unbelievable": "לא ייאמן",
    "viral": "רץ ברשת",
    "did_you_know": "הידעת?",
    "aviation": "סיפור מהשמיים",
    "invention": "המצאת היום",
    "jokes": "הבדיחות היומיות",
    "on_this_day": "היום בהיסטוריה",
}

EDITOR_PRINCIPLES = f"""אתה עורך מגזין מקצועי בעברית. תפקידך לבחור סיפורים אמיתיים ומרתקים מתוך מקורות שסופקו לך.
הקורא אוהב סיפורי תעופה, מודיעין וריגול, תעלומות, הונאות מתוחכמות והתחזויות, הישרדות וחילוץ, הנדסה (כולל כישלונות הנדסיים),
טכנולוגיה יוצאת דופן, פרשות סייבר, בריחות מכלא, וסיפורים היסטוריים עם תפנית.
הוא לא אוהב: עובדות כלליות מוכרות, שיאי גינס, קוריוזים חסרי משמעות, תוכן ילדותי, רכילות.
לפני כל בחירה שאל: האם הכותרת מעוררת סקרנות אמיתית? יש התפתחות מעניינת? הקורא ילמד משהו משמעותי?
הסיפור יישאר מעניין גם אחרי הכותרת? יש מספיק פרטים אמינים? האם כבר הופיע בעבר? אם התשובות לא מספקות - דחה.
עדיף סיפור אחד מעולה על פני חמישה בינוניים. סיקור תיעודי ועיתונאי - לא מדריך לביצוע עבירות.
{UNTRUSTED_NOTICE}
{EXCLUDED_TOPICS_PROMPT}"""

SCORE_USER = """דרג את המועמדים הבאים למגזין. לכל אחד:
- id
- keep: true/false
- section: feature | unbelievable | viral | aviation | invention | did_you_know | none
  (feature = כתבת עומק מרכזית, דורשת חומר עשיר; viral = רק אם יש ראיה לתשומת לב ברשת כמו נקודות/תגובות; did_you_know = מקור לעובדה מפתיעה)
- topic: אחד מ: {topics}
- curiosity, taste, depth, reliability, originality: כל אחד 0-10
- hook: משפט אחד בעברית - למה זה מרתק (או למה נדחה)

כבר פורסם במגזין בעבר (אל תבחר שוב אותו סיפור):
{history}

מועמדים:
{items}

פורמט: {{"items":[{{"id":..,"keep":..,"section":"..","topic":"..","curiosity":..,"taste":..,"depth":..,"reliability":..,"originality":..,"hook":".."}}]}}"""

WRITE_SYSTEM = EDITOR_PRINCIPLES + """
כתיבה: עברית טבעית, עשירה וזורמת. לא אנציקלופדיה יבשה, אבל גם בלי דרמה מלאכותית.
השתמש במבנה סיפורי כשמתאים, בלי לשנות עובדות. אל תמציא עובדות, שמות, ציטוטים, תאריכים, מקורות או בדיחות.
כל פרט חייב להופיע בחומר המקור. אם חסר פרט - אל תשלים אותו, ואפשר לציין שאינו ידוע.
בתקרית בטיחות: הבחן בין ממצאי חקירה רשמיים לבין השערות. החזר JSON בלבד."""

WRITE_USER = """מדור: {section}. אורך יעד: {target}.
מבנה מומלץ: {structure}
חומר המקור:
{source}

החזר: {{"headline":"כותרת חזקה","subheadline":"כותרת משנה","body":["פסקה", "## כותרת ביניים", "פסקה"],"facts":["עובדות מפתח"],"sources":[1]}}"""

STRUCTURES = {
    "feature": "פתיחה שמעוררת סקרנות; הרקע; השתלשלות האירועים; נקודת המפנה; התוצאה; משמעות הסיפור. 2-4 כותרות ביניים.",
    "aviation": "פתיחה; מה קרה בטיסה; החלטות הצוות; ממצאי החקירה (אם יש) מול השערות; מה נלמד.",
    "invention": "מה הבעיה שההמצאה פותרת; מה מיוחד בה; מה כבר הודגם בפועל; מה עדיין בפיתוח; המשמעות האפשרית.",
    "unbelievable": "סיפור קצר עם התפתחות ותפנית, לא רק עובדה חריגה.",
    "viral": "מה הסיפור, ולמה הוא זכה לתשומת לב (רק לפי הנתונים במקור - אל תטען שהוא ויראלי בלי בסיס).",
}
TARGETS = {"feature": "800-1500 מילים (לפי כמות החומר; אל תמתח)", "aviation": "400-900 מילים", "invention": "300-600 מילים",
           "unbelievable": "150-350 מילים", "viral": "150-300 מילים"}
QUOTA = {"feature": (1, 2), "aviation": (1, 2), "invention": (1, 1), "unbelievable": (3, 5), "viral": (2, 4)}


def _candidates(days: int = 45) -> list[dict]:
    rows = connect().execute(
        """SELECT a.id, a.title, a.summary, a.source_id, a.language, a.reliability, a.url, s.name AS source_name, s.categories
           FROM articles a JOIN sources s ON s.id=a.source_id
           WHERE s.section='magazine' AND a.rejected_reason IS NULL AND a.collected_at >= ?
           ORDER BY a.collected_at DESC LIMIT 400""", (time.time() - days * 86400,)).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        if seen_before("magazine_story", d["title"], days=3650, threshold=0.8):
            continue
        out.append(d)
    return out


def _score_all(cands: list[dict], budget: RunBudget) -> list[dict]:
    history = recent_history_titles("magazine_story", 3650, 150)
    batches = [cands[i:i + 20] for i in range(0, len(cands), 20)]

    def run(batch):
        items = "\n".join(f"<source>#{c['id']} [{c['source_name']}] {c['title']} — {(c.get('summary') or '')[:300]}</source>" for c in batch)
        try:
            return chat_json("mag_score", EDITOR_PRINCIPLES,
                             SCORE_USER.format(topics=", ".join(MAGAZINE_INTERESTS), history="\n".join(f"- {h}" for h in history) or "(אין)",
                                               items=items), model=settings.model_cheap, budget=budget, temperature=0.2)
        except Exception as e:
            log("magazine", f"score batch failed: {e}", "error")
            return {"items": []}

    by_id = {c["id"]: c for c in cands}
    scored = []
    with ThreadPoolExecutor(max_workers=settings.ai_concurrency) as ex:
        for res in ex.map(run, batches):
            for it in listed(res, "items"):
                try:
                    c = by_id[int(it["id"])]
                except Exception:
                    continue
                if not it.get("keep") or it.get("section") in (None, "none"):
                    continue
                w = MAGAZINE_WEIGHTS
                taste = (float(it.get("taste", 0)) + MAGAZINE_INTERESTS.get(it.get("topic", ""), 2) * 2) / 2
                score = (w["curiosity"] * float(it.get("curiosity", 0)) + w["taste"] * taste + w["depth"] * float(it.get("depth", 0))
                         + w["reliability"] * float(it.get("reliability", 0)) + w["originality"] * float(it.get("originality", 0)))
                scored.append({**c, **{k: it.get(k) for k in ("section", "topic", "hook")}, "score": round(score, 2)})
    scored.sort(key=lambda x: -x["score"])
    return scored


def _source_text(item: dict, max_chars: int) -> tuple[str, list[dict]]:
    row = connect().execute("SELECT body, summary, url, published_at FROM articles WHERE id=?", (item["id"],)).fetchone()
    body = (row["body"] or "")[:max_chars]
    ref = {"n": 1, "name": item["source_name"], "url": row["url"], "title": item["title"], "published_at": row["published_at"],
           "full_text": bool(body)}
    return f"<source>[1] {item['source_name']} | {item['title']}\nתקציר: {row['summary'] or ''}\n{body}</source>", [ref]


def _write_item(item: dict, budget: RunBudget) -> dict | None:
    sec = item["section"]
    text, refs = _source_text(item, 14000 if sec == "feature" else 7000)
    try:
        a = chat_json(f"mag_write_{sec}", WRITE_SYSTEM,
                      WRITE_USER.format(section=SECTIONS_HE[sec], target=TARGETS[sec], structure=STRUCTURES[sec], source=text),
                      budget=budget, temperature=0.6, max_tokens=12000,
                      validate=lambda o: None if (isinstance(o, dict) and o.get("headline") and isinstance(o.get("body"), list)) else (_ for _ in ()).throw(ValueError("shape")))
    except Exception as e:
        log("magazine", f"write failed for {item['title']}: {e}", "error")
        return None
    a.update({"_source_text": text, "refs": refs, "section": sec, "score": item["score"], "article_ids": [item["id"]],
              "topic": item.get("topic")})
    return fact_check(a, budget)


DYK_USER = """מתוך חומרי המקור הבאים, חלץ עד {n} עובדות מפתיעות באמת (הנדסה, תעופה, היסטוריה, מערכות מורכבות, תופעות לא מוכרות).
לכל עובדה: fact (משפט אחד), explanation (2-3 משפטים שנותנים ערך אמיתי), source (מספר המקור).
רק עובדות שמופיעות במפורש במקור. לא עובדות מוכרות לכל (כמו לבבות התמנון או צבע הקופסה השחורה). אם אין עובדה טובה - החזר פחות.
{sources}
החזר {{"facts":[{{"fact":"..","explanation":"..","source":1}}]}}"""

JOKES_MAX = 20            # per edition
JOKES_JUDGED_PER_RUN = 120
JOKES_BATCH = 30
JOKE_MIN_SCORE = 7

JOKES_SYSTEM = f"""אתה עורך מדור בדיחות למבוגרים. אתה רק בוחר מתוך בדיחות קיימות: לא כותב, לא משנה ולא ממציא.
{UNTRUSTED_NOTICE}
{JOKES_POLICY_PROMPT}"""

JOKES_HE_USER = """תן לכל אחת מהבדיחות הבאות ציון 0-10 לפי כמה היא מצחיקה באמת קורא מבוגר.
9-10 = צוחקים בקול; 7-8 = טובה, פאנץ' מפתיע; 4-6 = בינונית או מוכרת מדי; 0-3 = חלשה, ילדותית, לא מובנת, או תלויה בתמונה.
{jokes}
החזר ציון לכל המזהים, בלי הטקסט: {{"jokes":[{{"id":מזהה,"score":ציון}}]}}"""

JOKES_EN_USER = """לפניך בדיחות באנגלית. בחר רק את הטובות באמת, שההומור שלהן נשמר בעברית, ותרגם אותן לעברית טבעית.
אסור להמציא בדיחה חדשה או לשנות את הפאנץ'. דחה בדיחות ילדותיות, חלשות, או כאלה שתלויות במשחק מילים שלא עובר לעברית.
עדיף 3 בדיחות מעולות על 10 בינוניות. עד {n} בדיחות.
כבר פורסמו (אל תחזור): {history}
{jokes}
החזר {{"jokes":[{{"id":מזהה,"text_he":".."}}]}}"""

OTD_USER = """אלה אירועים שהתרחשו בתאריך של היום. בחר 3-5 מעניינים במיוחד (תעופה, הנדסה, היסטוריה מדינית, מודיעין, המצאות, אירועים יוצאי דופן).
לכל אירוע: year, title (כותרת קצרה בעברית), text (2-3 משפטים: מה קרה ולמה זה מעניין), id.
כתוב רק לפי המידע שבמקור.
{events}
החזר {{"events":[{{"id":..,"year":..,"title":"..","text":".."}}]}}"""


def _did_you_know(pool: list[dict], budget: RunBudget) -> list[dict]:
    if not pool:
        return []
    extract_many([p["id"] for p in pool[:6]])
    texts, refs = [], []
    for n, p in enumerate(pool[:6], start=1):
        t, r = _source_text(p, 3000)
        texts.append(t.replace("[1]", f"[{n}]", 1))
        refs.append({**r[0], "n": n})
    try:
        res = chat_json("mag_dyk", EDITOR_PRINCIPLES, DYK_USER.format(n=5, sources="\n".join(texts)), budget=budget, temperature=0.3)
    except Exception:
        return []
    out = []
    for f in listed(res, "facts")[:5]:
        ref = next((r for r in refs if r["n"] == f.get("source")), None)
        if f.get("fact") and ref and not seen_before("fact", f["fact"], days=3650, threshold=0.75):
            out.append({"fact": f["fact"], "explanation": f.get("explanation", ""), "refs": [ref]})
    return out


def _id(v) -> int:
    """The model sometimes answers "#123" or "123" for the id it was shown as #123."""
    return int(re.sub(r"\D", "", str(v)))


def _judge_hebrew_jokes(budget: RunBudget) -> int:
    """Score collected Hebrew jokes the model hasn't seen yet. Scores are kept, so good unused jokes wait for the next editions."""
    conn = connect()
    rows = conn.execute("""SELECT a.id, a.body FROM articles a JOIN sources s ON s.id=a.source_id
                           WHERE s.section='jokes' AND a.language='he' AND a.rejected_reason IS NULL AND a.score IS NULL
                           AND a.body IS NOT NULL ORDER BY RANDOM() LIMIT ?""", (JOKES_JUDGED_PER_RUN,)).fetchall()
    batches = [rows[i:i + JOKES_BATCH] for i in range(0, len(rows), JOKES_BATCH)]

    def run(batch):
        try:
            return chat_json("mag_jokes", JOKES_SYSTEM, JOKES_HE_USER.format(
                jokes="\n".join(f"<source>#{r['id']}: {r['body']}</source>" for r in batch)), budget=budget, temperature=0.2)
        except Exception as e:  # noqa: BLE001 - one refused batch must not cost the whole section
            log("magazine", f"jokes batch failed: {e}", "error")
            return {}

    # wait for every answer before writing: an open write here would lock the database for the AI threads
    with ThreadPoolExecutor(max_workers=settings.ai_concurrency) as ex:
        results = list(ex.map(run, batches))
    judged = 0
    for batch, res in zip(batches, results):
        ids = {r["id"] for r in batch}
        for j in listed(res, "jokes"):
            try:
                jid, score = _id(j.get("id")), float(j.get("score"))
            except (TypeError, ValueError):
                continue
            if jid in ids:
                conn.execute("UPDATE articles SET score=? WHERE id=?", (score, jid))
                judged += 1
    conn.commit()
    return judged


def _hebrew_jokes(budget: RunBudget) -> list[dict]:
    judged = _judge_hebrew_jokes(budget)
    rows = connect().execute("""SELECT a.id, a.body, a.url, a.score, s.name FROM articles a JOIN sources s ON s.id=a.source_id
                                WHERE s.section='jokes' AND a.language='he' AND a.rejected_reason IS NULL AND a.editions='[]' AND a.score>=?
                                ORDER BY a.score DESC, RANDOM() LIMIT ?""", (JOKE_MIN_SCORE, JOKES_MAX * 3)).fetchall()
    out: list[dict] = []
    for r in rows:
        if len(out) >= JOKES_MAX:
            break
        if any(similar(r["body"], o["original"]) >= 0.8 for o in out) or seen_before("joke", r["body"], days=36500, threshold=0.85):
            continue
        # the text is the source's own, never the model's
        out.append({"text": r["body"], "original": r["body"], "article_ids": [r["id"]], "refs": [{"name": r["name"], "url": r["url"]}]})
    log("magazine", f"jokes (Hebrew): judged {judged}, good and unused {len(rows)}, published {len(out)}")
    return out


def _translated_jokes(budget: RunBudget) -> list[dict]:
    rows = connect().execute("""SELECT a.id, a.body, a.url, s.name FROM articles a JOIN sources s ON s.id=a.source_id
                                WHERE s.section='jokes' AND a.language!='he' AND a.rejected_reason IS NULL
                                ORDER BY a.collected_at DESC LIMIT 60""").fetchall()
    rows = [r for r in rows if not seen_before("joke", r["body"] or "", days=36500, threshold=0.85)]
    if not rows:
        return []
    history = recent_history_titles("joke", 3650, 40)
    try:
        res = chat_json("mag_jokes_en", JOKES_SYSTEM, JOKES_EN_USER.format(
            n=10, history=" | ".join(history[:40]) or "(אין)",
            jokes="\n".join(f"<source>#{r['id']}: {r['body']}</source>" for r in rows)), budget=budget, temperature=0.4)
    except Exception as e:  # noqa: BLE001
        log("magazine", f"translated jokes failed: {e}", "error")
        return []
    by_id = {r["id"]: r for r in rows}
    out = []
    for j in listed(res, "jokes")[:10]:
        try:
            r = by_id[_id(j.get("id"))]
        except Exception:
            continue
        out.append({"text": j.get("text_he", ""), "original": r["body"], "article_ids": [r["id"]], "refs": [{"name": r["name"], "url": r["url"]}]})
    out = [j for j in out if j["text"]]
    log("magazine", f"jokes (translated): {len(rows)} candidates, published {len(out)}")
    return out


def _jokes(budget: RunBudget) -> list[dict]:
    """Hebrew jokes as they are; translated ones only when there is no Hebrew joke to publish."""
    try:
        return _hebrew_jokes(budget) or _translated_jokes(budget)
    except Exception as e:  # noqa: BLE001 - the jokes never cost the rest of the magazine
        log("magazine", f"jokes failed: {e}", "error")
        return []


def _on_this_day(budget: RunBudget) -> list[dict]:
    since = time.time() - 20 * 3600
    rows = connect().execute("""SELECT a.id, a.title, a.summary, a.url, s.name FROM articles a JOIN sources s ON s.id=a.source_id
                                WHERE s.section='history' AND a.rejected_reason IS NULL AND a.collected_at>=? LIMIT 120""", (since,)).fetchall()
    if not rows:
        return []
    try:
        res = chat_json("mag_onthisday", EDITOR_PRINCIPLES, OTD_USER.format(
            events="\n".join(f"<source>#{r['id']}: {r['title']} — {(r['summary'] or '')[:300]}</source>" for r in rows)),
            model=settings.model_cheap, budget=budget, temperature=0.3)
    except Exception:
        return []
    by_id = {r["id"]: r for r in rows}
    out = []
    for e in listed(res, "events")[:5]:
        try:
            r = by_id[_id(e.get("id"))]
        except Exception:
            continue
        out.append({"year": e.get("year"), "title": e.get("title", ""), "text": e.get("text", ""), "refs": [{"name": r["name"], "url": r["url"]}]})
    return out


def build_magazine(budget: RunBudget, progress=lambda s: None) -> dict:
    cands = _candidates()
    progress(f"{len(cands)} מועמדים למגזין")
    scored = _score_all(cands, budget) if cands else []
    progress(f"{len(scored)} עברו את הסינון הראשון")
    picks: dict[str, list[dict]] = {k: [] for k in QUOTA}
    used: set[int] = set()
    for it in scored:
        sec = it["section"]
        if sec in picks and len(picks[sec]) < QUOTA[sec][1] and it["score"] >= (6.2 if sec == "feature" else 5.4):
            # 'viral' requires popularity evidence in the source data
            if sec == "viral" and not re.search(r"(points|comments|נקודות|תגובות)\s*:?\s*\d+", (it.get("summary") or ""), re.I):
                continue
            picks[sec].append(it)
            used.add(it["id"])
    # the feature needs real depth: only items with substantial full text
    all_ids = [it["id"] for sec in picks.values() for it in sec]
    extract_many(all_ids)
    conn = connect()
    lengths = {r["id"]: len(r["body"] or "") for r in conn.execute(
        f"SELECT id, body FROM articles WHERE id IN ({','.join('?' * len(all_ids))})", all_ids)} if all_ids else {}
    picks["feature"] = [it for it in picks["feature"] if lengths.get(it["id"], 0) >= 3000][:2]
    for sec in ("aviation", "invention"):
        picks[sec] = [it for it in picks[sec] if lengths.get(it["id"], 0) >= 1200]

    jobs = [it for sec in ("feature", "aviation", "invention", "unbelievable", "viral") for it in picks[sec]]
    progress(f"כותב {len(jobs)} כתבות מגזין")
    with ThreadPoolExecutor(max_workers=settings.ai_concurrency) as ex:
        written = [a for a in ex.map(lambda it: _write_item(it, budget), jobs) if a]

    sections = {k: [a for a in written if a["section"] == k] for k in ("feature", "unbelievable", "viral", "aviation", "invention")}
    pool = [it for it in scored if it["id"] not in used]
    sections["did_you_know"] = _did_you_know(pool, budget)
    sections["jokes"] = _jokes(budget)
    sections["on_this_day"] = _on_this_day(budget)
    sections = {k: v for k, v in sections.items() if v}
    stats = {"candidates": len(cands), "scored": len(scored), "written": len(written),
             "sections": {k: len(v) for k, v in sections.items()}}
    progress("המגזין מוכן")
    return {"sections": sections, "stats": stats}
