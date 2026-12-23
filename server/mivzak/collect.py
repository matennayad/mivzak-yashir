"""Collection: RSS/Atom + a few JSON APIs, polite fetching with retry/backoff, extraction with cache."""
from __future__ import annotations

import hashlib
import html
import json
import re
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import urlsplit, urlunsplit, parse_qsl, urlencode

import feedparser
import httpx
import trafilatura

from .config import settings
from .content_policy import joke_reject_reason, prefilter_reason
from .db import connect, log
from .sources import list_sources, mark_result

_TRACKING = {"utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content", "fbclid", "gclid", "ref", "at_medium", "at_campaign"}


def canonical_url(url: str) -> str:
    try:
        p = urlsplit(url.strip())
        q = [(k, v) for k, v in parse_qsl(p.query, keep_blank_values=True) if k.lower() not in _TRACKING]
        return urlunsplit((p.scheme.lower(), p.netloc.lower(), p.path, urlencode(q), ""))
    except Exception:
        return url


def clean_text(s: str | None) -> str:
    if not s:
        return ""
    s = html.unescape(re.sub(r"<[^>]+>", " ", s))
    return re.sub(r"\s+", " ", s).strip()


def _client() -> httpx.Client:
    return httpx.Client(timeout=settings.http_timeout, follow_redirects=True,
                        headers={"User-Agent": settings.user_agent, "Accept-Language": "he,en;q=0.8"})


def fetch(url: str, client: httpx.Client, retries: int = 3, headers: dict | None = None) -> httpx.Response:
    """GET with exponential backoff on network errors / 429 / 5xx. 4xx (other than 429) fails fast."""
    delay = 1.5
    last_exc: Exception | None = None
    for attempt in range(retries):
        try:
            r = client.get(url, headers=headers or {})
            if r.status_code == 429 or r.status_code >= 500:
                last_exc = httpx.HTTPStatusError(f"HTTP {r.status_code}", request=r.request, response=r)
            else:
                return r
        except httpx.HTTPError as e:
            last_exc = e
        if attempt < retries - 1:
            time.sleep(delay)
            delay *= 2.5
    raise last_exc or RuntimeError("fetch failed")


def _ts(entry) -> float | None:
    for key in ("published_parsed", "updated_parsed"):
        t = entry.get(key)
        if t:
            try:
                return datetime(*t[:6], tzinfo=timezone.utc).timestamp()
            except Exception:
                pass
    for key in ("published", "updated"):
        if entry.get(key):
            try:
                return parsedate_to_datetime(entry[key]).timestamp()
            except Exception:
                pass
    return None


def fingerprint(title: str) -> str:
    norm = re.sub(r"[^\w\u0590-\u05FF ]+", " ", title.lower())
    norm = " ".join(w for w in norm.split() if len(w) > 1)
    return hashlib.sha1(norm.encode()).hexdigest()[:16]


def _store(conn, src: dict, url: str, title: str, summary: str, published: float | None, body: str | None = None,
           extract_status: str = "none") -> bool:
    url = canonical_url(url)
    title = clean_text(title)
    summary = clean_text(summary)[:2000]
    if not title or not url:
        return False
    if conn.execute("SELECT 1 FROM articles WHERE url=?", (url,)).fetchone():
        return False
    reason = joke_reject_reason(f"{title} {body or summary}") if src.get("section") == "jokes" else prefilter_reason(title, summary)
    conn.execute(
        """INSERT INTO articles(source_id,url,title,summary,body,language,published_at,collected_at,category,reliability,
           usage_terms,extract_status,fingerprint,rejected_reason) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (src["id"], url, title, summary, body, src["language"], published, time.time(),
         src["categories"][0] if src["categories"] else None, src["reliability"], src.get("usage_terms"),
         extract_status, fingerprint(title), f"policy:{reason}" if reason else None),
    )
    return True


def collect_rss(src: dict, client: httpx.Client) -> int:
    conn = connect()
    headers = {}
    if src.get("etag"):
        headers["If-None-Match"] = src["etag"]
    if src.get("last_modified"):
        headers["If-Modified-Since"] = src["last_modified"]
    r = fetch(src["url"], client, headers=headers)
    if r.status_code == 304:
        return 0
    if r.status_code >= 400:
        raise RuntimeError(f"HTTP {r.status_code}")
    feed = feedparser.parse(r.content)
    if feed.bozo and not feed.entries:
        raise RuntimeError(f"feed parse error: {feed.bozo_exception}")
    n = 0
    for e in feed.entries[: settings.max_items_per_source]:
        link = e.get("link") or ""
        summary = e.get("summary") or e.get("description") or ""
        if _store(conn, src, link, e.get("title", ""), summary, _ts(e)):
            n += 1
    conn.execute("UPDATE sources SET etag=?, last_modified=? WHERE id=?",
                 (r.headers.get("etag"), r.headers.get("last-modified"), src["id"]))
    conn.commit()
    return n


def collect_jokeapi(src: dict, client: httpx.Client) -> int:
    conn = connect()
    r = fetch(src["url"], client)
    r.raise_for_status()
    data = r.json()
    jokes = data.get("jokes") or ([data] if data.get("joke") else [])
    n = 0
    for j in jokes:
        text = j.get("joke") or ""
        if not text or j.get("safe") is False:
            continue
        url = f"https://v2.jokeapi.dev/joke/Any?idRange={j.get('id')}"
        if _store(conn, src, url, text[:200], text, None, body=text, extract_status="ok"):
            n += 1
    conn.commit()
    return n


def collect_icanhaz(src: dict, client: httpx.Client) -> int:
    conn = connect()
    n = 0
    page = int(time.time() // 86400) % 20 + 1  # rotate through pages day by day
    r = fetch(src["url"].format(page=page), client, headers={"Accept": "application/json"})
    r.raise_for_status()
    for j in r.json().get("results", []):
        url = f"https://icanhazdadjoke.com/j/{j['id']}"
        if _store(conn, src, url, j["joke"][:200], j["joke"], None, body=j["joke"], extract_status="ok"):
            n += 1
    conn.commit()
    return n


MAX_JOKE_CHARS = 1500  # longer pieces are stories and lists; they take too long over the line


def joke_text(raw: str) -> str:
    """The joke as published, without HTML and with one line break between lines."""
    s = html.unescape(re.sub(r"<[^>]+>", "", re.sub(r"(?i)<br\s*/?>|</p>", "\n", raw or "")))
    return "\n".join(ln for ln in (re.sub(r"[^\S\n]+", " ", x).strip() for x in s.splitlines()) if ln)


def collect_bdihot(src: dict, client: httpx.Client) -> int:
    """The feed gives one random joke per request: ask a few times, more while the stock is small."""
    conn = connect()
    stock = conn.execute("SELECT COUNT(*) FROM articles WHERE source_id=? AND rejected_reason IS NULL AND editions='[]'",
                         (src["id"],)).fetchone()[0]
    n = got = 0
    last_exc: Exception | None = None
    for i in range(40 if stock < 300 else 12):
        if i:
            time.sleep(0.4)
        try:
            r = fetch(src["url"], client, retries=1)
            r.raise_for_status()
            j = r.json()["joke"]
            text, url, title = joke_text(j["content"]), j["url"], j.get("title") or ""
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as e:
            last_exc = e
            if i >= 2 and not got:
                break  # the site is down, don't insist
            continue
        got += 1
        if text and len(text) <= MAX_JOKE_CHARS and _store(conn, src, url, title or text[:80], text, None, body=text, extract_status="ok"):
            n += 1
        conn.commit()
    if not got:
        raise RuntimeError(f"no joke received: {last_exc}")
    return n


def collect_onthisday(src: dict, client: httpx.Client) -> int:
    from zoneinfo import ZoneInfo
    conn = connect()
    now = datetime.now(ZoneInfo(settings.timezone))
    r = fetch(src["url"].format(mm=f"{now.month:02d}", dd=f"{now.day:02d}"), client)
    r.raise_for_status()
    n = 0
    for ev in r.json().get("events", []):
        pages = ev.get("pages") or []
        page_url = pages[0]["content_urls"]["desktop"]["page"] if pages and pages[0].get("content_urls") else ""
        extract = " ".join(p.get("extract", "") for p in pages[:2])
        title = f"{ev.get('year')}: {ev.get('text', '')}"
        url = page_url or f"https://en.wikipedia.org/wiki/{now.strftime('%B')}_{now.day}#{ev.get('year')}"
        url = f"{url}#onthisday-{now.month:02d}{now.day:02d}-{ev.get('year')}"
        if _store(conn, src, url, title, extract, None, body=extract, extract_status="ok"):
            n += 1
    conn.commit()
    return n


COLLECTORS = {
    "rss": collect_rss,
    "api_jokeapi": collect_jokeapi,
    "api_icanhazdadjoke": collect_icanhaz,
    "api_bdihot": collect_bdihot,
    "api_wikimedia_onthisday": collect_onthisday,
}


def collect_source(src: dict, force: bool = False) -> tuple[str, int, str]:
    now = time.time()
    if not force and src.get("last_fetch") and now - src["last_fetch"] < src["min_interval_sec"]:
        return src["id"], 0, "skipped (rate limit)"
    if src["fail_streak"] >= 5 and src.get("last_failure") and now - src["last_failure"] < 3600 * min(24, src["fail_streak"]):
        return src["id"], 0, "skipped (cooling down after failures)"
    t0 = time.time()
    try:
        with _client() as client:
            n = COLLECTORS[src["kind"]](src, client)
        mark_result(src["id"], True, n, (time.time() - t0) * 1000)
        return src["id"], n, "ok"
    except Exception as e:  # one bad source never stops the run
        mark_result(src["id"], False, error=str(e))
        return src["id"], 0, f"error: {e}"


def collect_all(sections: list[str] | None = None, force: bool = False, run: str = "collect") -> dict:
    srcs = [s for s in list_sources() if not sections or s["section"] in sections]
    results = {}
    with ThreadPoolExecutor(max_workers=6) as ex:
        for sid, n, status in ex.map(lambda s: collect_source(s, force), srcs):
            results[sid] = {"new": n, "status": status}
    ok = sum(1 for r in results.values() if r["status"] == "ok")
    log(run, f"collected from {ok}/{len(srcs)} sources, new items: {sum(r['new'] for r in results.values())}")
    return results


# ---------------- extraction ----------------
def _cached(url: str):
    row = connect().execute("SELECT body, status FROM extract_cache WHERE url=?", (url,)).fetchone()
    return (row["body"], row["status"]) if row else None


def _download_and_extract(url: str, client: httpx.Client) -> tuple[str | None, str]:
    """Network + parsing only (thread-safe, no DB writes)."""
    try:
        r = fetch(url, client, retries=2)
        if r.status_code in (401, 402, 403):
            return None, "summary_only"
        if r.status_code >= 400:
            return None, "failed"
        text = trafilatura.extract(r.text, include_comments=False, include_tables=False, favor_precision=True,
                                   deduplicate=True, url=url)
        if text and len(text) > 300:
            return _strip_boilerplate(text), "ok"
        return None, "summary_only"
    except Exception:
        return None, "failed"


def extract(url: str) -> tuple[str | None, str]:
    """Return (body, status). Cached. Only publicly accessible pages; paywalls/blocks are respected (summary_only)."""
    hit = _cached(url)
    if hit:
        return hit
    with _client() as client:
        body, status = _download_and_extract(url, client)
    conn = connect()
    conn.execute("INSERT OR REPLACE INTO extract_cache(url, body, status, ts) VALUES(?,?,?,?)", (url, body, status, time.time()))
    conn.commit()
    return body, status


_BOILER = re.compile(r"^(לכתבה המלאה|קראו עוד|פרסומת|תגיות|שתפו|הצטרפו לערוץ|Advertisement|Read more|Sign up|Share this|Related:).*$",
                     re.IGNORECASE | re.MULTILINE)


def _strip_boilerplate(text: str) -> str:
    text = _BOILER.sub("", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()[:12000]


def extract_many(article_ids: list[int], workers: int = 6) -> int:
    if not article_ids:
        return 0
    conn = connect()
    rows = [dict(r) for r in conn.execute(
        f"SELECT a.id, a.url, s.extract_full FROM articles a JOIN sources s ON s.id=a.source_id WHERE a.id IN ({','.join('?' * len(article_ids))})",
        article_ids)]
    results: dict[int, tuple] = {}
    todo = []
    for r in rows:
        if not r["extract_full"]:
            continue
        hit = _cached(r["url"])
        if hit:
            results[r["id"]] = hit
        else:
            todo.append(r)
    with _client() as client, ThreadPoolExecutor(max_workers=workers) as ex:
        fetched = list(ex.map(lambda r: (r, _download_and_extract(r["url"], client)), todo))
    now = time.time()
    for r, (body, status) in fetched:
        conn.execute("INSERT OR REPLACE INTO extract_cache(url, body, status, ts) VALUES(?,?,?,?)", (r["url"], body, status, now))
        results[r["id"]] = (body, status)
    for aid, (body, status) in results.items():
        conn.execute("UPDATE articles SET body=COALESCE(?, body), extract_status=? WHERE id=?", (body, status, aid))
    conn.commit()
    return sum(1 for b, st in results.values() if st == "ok")
