"""Duplicate detection and event clustering.

Stage 1 (free): normalized-title fuzzy similarity + shared rare tokens (names/places/numbers) -> clusters.
Stage 2 (AI, in the editor): the triage model may merge clusters it recognizes as the same event (event_key).
History: every published event/story/joke/fact is stored in sent_history with its fingerprint + key terms,
and new candidates are compared against it (fuzzy), so a re-published story is recognized.
"""
from __future__ import annotations

import re
import time

from rapidfuzz import fuzz

from .db import connect

_STOP = set("""של את על עם אל לא כי זה זו הוא היא הם הן גם אך או אם כל יותר אחרי לפני בין תוך מול נגד כך היום אמש הלילה
the a an of to in on for and or is are was were be by with from at as that this after before over new says said""".split())
_PREFIX = re.compile(r"^(?:ו|ה|ב|ל|מ|ש|כ|וה|וב|ול|ומ|וש|שה|שב|של|מה|כש|לכ)(?=[\u05d0-\u05ea]{3,})")


def tokens(text: str) -> set[str]:
    out = set()
    for w in re.findall(r"[\u05d0-\u05eaA-Za-z0-9\"'-]+", text.lower()):
        w = w.strip("\"'-")
        if len(w) < 2 or w in _STOP:
            continue
        out.add(_PREFIX.sub("", w))
    return out


def similar(a: str, b: str) -> float:
    """0..1 similarity of two headlines (+summaries)."""
    ta, tb = tokens(a), tokens(b)
    if not ta or not tb:
        return 0.0
    jacc = len(ta & tb) / len(ta | tb)
    fz = fuzz.token_set_ratio(" ".join(sorted(ta)), " ".join(sorted(tb))) / 100
    nums = set(re.findall(r"\d{2,}", a)) & set(re.findall(r"\d{2,}", b))
    return max(jacc * 1.4, fz * 0.85) + (0.1 if nums else 0)


def cluster(items: list[dict], threshold: float = 0.62) -> list[list[dict]]:
    """Greedy single-pass clustering over items sorted by time. Each item: id, title, summary."""
    clusters: list[list[dict]] = []
    reps: list[str] = []
    for it in items:
        text = f"{it['title']} {it.get('summary') or ''}"[:400]
        best, best_i = 0.0, -1
        for i, rep in enumerate(reps):
            s = similar(text, rep)
            if s > best:
                best, best_i = s, i
        if best >= threshold:
            clusters[best_i].append(it)
        else:
            clusters.append([it])
            reps.append(text)
    return clusters


def seen_before(kind: str, title: str, days: int = 30, threshold: float = 0.72) -> dict | None:
    """Return the matching history row if a similar item was already sent."""
    rows = connect().execute("SELECT title, key_facts, edition_id, sent_at FROM sent_history WHERE kind=? AND sent_at>=?",
                             (kind, time.time() - days * 86400)).fetchall()
    best = None
    best_s = threshold
    for r in rows:
        s = similar(title, f"{r['title']} {r['key_facts'] or ''}")
        if s >= best_s:
            best, best_s = dict(r), s
    return best


def remember(kind: str, title: str, key_facts: str, edition_id: str) -> None:
    from .collect import fingerprint
    conn = connect()
    conn.execute("INSERT INTO sent_history(kind,fingerprint,title,key_facts,edition_id,sent_at) VALUES(?,?,?,?,?,?)",
                 (kind, fingerprint(title), title, key_facts[:1000], edition_id, time.time()))
    conn.commit()


def recent_history_titles(kind: str, days: int, limit: int = 120) -> list[str]:
    rows = connect().execute("SELECT title FROM sent_history WHERE kind=? AND sent_at>=? ORDER BY sent_at DESC LIMIT ?",
                             (kind, time.time() - days * 86400, limit)).fetchall()
    return [r[0] for r in rows]
