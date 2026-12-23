"""Source registry. Sources live in the DB; this file only seeds the defaults.

Each entry was checked from the build environment (see docs/SOURCES.md for the result of each check).
Adding/removing a source never touches the editors: the editors only see normalized articles.
"""
from __future__ import annotations

import json
import time

from .db import connect

# id, name, url, kind, section, categories, language, reliability, extract_full, min_interval_sec, usage_terms
DEFAULT_SOURCES: list[dict] = [
    # ---- Israeli news ----
    dict(id="ynet_main", name="ynet - מבזקים", url="https://www.ynet.co.il/Integration/StoryRss2.xml", kind="rss", section="news",
         categories=["israel", "security", "politics"], language="he", reliability=0.8),
    dict(id="ynet_news", name="ynet - חדשות", url="https://www.ynet.co.il/Integration/StoryRss1854.xml", kind="rss", section="news",
         categories=["israel", "world"], language="he", reliability=0.8),
    dict(id="maariv_news", name="מעריב - חדשות", url="https://www.maariv.co.il/Rss/RssChadashot", kind="rss", section="news",
         categories=["israel", "politics", "security"], language="he", reliability=0.75),
    dict(id="maariv_flash", name="מעריב - מבזקים", url="https://www.maariv.co.il/Rss/RssFeedsMivzakiChadashot", kind="rss", section="news",
         categories=["israel"], language="he", reliability=0.7, extract_full=0),
    dict(id="inn_main", name="ערוץ 7", url="https://www.inn.co.il/Rss.aspx", kind="rss", section="news",
         categories=["israel", "politics", "security"], language="he", reliability=0.7),
    dict(id="inn_flash", name="ערוץ 7 - מבזקים", url="https://www.inn.co.il/Rss.aspx?act=0.1", kind="rss", section="news",
         categories=["israel"], language="he", reliability=0.7, extract_full=0),
    dict(id="n12_israel", name="N12 - בארץ", url="https://rcs.mako.co.il/rss/news-israel.xml", kind="rss", section="news",
         categories=["israel"], language="he", reliability=0.8),
    dict(id="n12_military", name="N12 - צבא וביטחון", url="https://rcs.mako.co.il/rss/news-military.xml", kind="rss", section="news",
         categories=["security"], language="he", reliability=0.8),
    dict(id="n12_world", name="N12 - בעולם", url="https://rcs.mako.co.il/rss/news-world.xml", kind="rss", section="news",
         categories=["world"], language="he", reliability=0.8),
    dict(id="globes_news", name="גלובס", url="https://www.globes.co.il/webservice/rss/rssfeeder.asmx/FeederNode?iID=2", kind="rss", section="news",
         categories=["economy", "israel"], language="he", reliability=0.8),
    # Blocked automated access (HTTP 403) at check time - kept disabled, can be re-enabled from the admin page.
    dict(id="israelhayom", name="ישראל היום", url="https://www.israelhayom.co.il/rss.xml", kind="rss", section="news",
         categories=["israel"], language="he", reliability=0.75, enabled=0),
    dict(id="kan_news", name="כאן חדשות", url="https://www.kan.org.il/rss/", kind="rss", section="news",
         categories=["israel"], language="he", reliability=0.8, enabled=0),
    dict(id="walla_news", name="וואלה חדשות", url="https://rss.walla.co.il/feed/1", kind="rss", section="news",
         categories=["israel"], language="he", reliability=0.75, enabled=0),

    # ---- International news ----
    dict(id="bbc_world", name="BBC World", url="https://feeds.bbci.co.uk/news/world/rss.xml", kind="rss", section="news",
         categories=["world"], language="en", reliability=0.9),
    dict(id="bbc_mideast", name="BBC Middle East", url="https://feeds.bbci.co.uk/news/world/middle_east/rss.xml", kind="rss", section="news",
         categories=["world", "diplomacy", "security"], language="en", reliability=0.9),
    dict(id="bbc_tech", name="BBC Technology", url="https://feeds.bbci.co.uk/news/technology/rss.xml", kind="rss", section="news",
         categories=["tech"], language="en", reliability=0.9),
    dict(id="guardian_world", name="The Guardian World", url="https://www.theguardian.com/world/rss", kind="rss", section="news",
         categories=["world"], language="en", reliability=0.85),

    # ---- Aviation (news + magazine) ----
    dict(id="avherald", name="The Aviation Herald", url="https://avherald.com/h?subscribe=rss", kind="rss", section="magazine",
         categories=["aviation"], language="en", reliability=0.9, min_interval_sec=1800),
    dict(id="simpleflying", name="Simple Flying", url="https://simpleflying.com/feed/", kind="rss", section="magazine",
         categories=["aviation"], language="en", reliability=0.7),
    dict(id="asn_news", name="Aviation Safety Network", url="https://aviation-safety.net/news/rss.php", kind="rss", section="magazine",
         categories=["aviation"], language="en", reliability=0.9),

    # ---- Magazine: deep stories, history, mysteries ----
    dict(id="smithsonian", name="Smithsonian Magazine", url="https://www.smithsonianmag.com/rss/latest_articles/", kind="rss", section="magazine",
         categories=["history", "mystery", "technology"], language="en", reliability=0.9),
    dict(id="atlasobscura", name="Atlas Obscura", url="https://www.atlasobscura.com/feeds/latest", kind="rss", section="magazine",
         categories=["mystery", "history"], language="en", reliability=0.75),
    dict(id="guardian_longread", name="The Guardian Long Read", url="https://www.theguardian.com/news/series/the-long-read/rss", kind="rss", section="magazine",
         categories=["fraud", "history", "survival", "intelligence"], language="en", reliability=0.85),
    dict(id="bbc_future", name="BBC Future", url="https://feeds.bbci.co.uk/future/rss.xml", kind="rss", section="magazine",
         categories=["technology", "history"], language="en", reliability=0.85, enabled=0),  # feed URL returned 404 at check time
    dict(id="bbc_science", name="BBC Science", url="https://feeds.bbci.co.uk/news/science_and_environment/rss.xml", kind="rss", section="magazine",
         categories=["technology"], language="en", reliability=0.9),

    # ---- Engineering / technology ----
    dict(id="ieee_spectrum", name="IEEE Spectrum", url="https://spectrum.ieee.org/feeds/feed.rss", kind="rss", section="magazine",
         categories=["technology", "engineering_failure"], language="en", reliability=0.9),
    dict(id="hackaday", name="Hackaday", url="https://hackaday.com/blog/feed/", kind="rss", section="magazine",
         categories=["technology"], language="en", reliability=0.7),
    dict(id="hn_best", name="Hacker News (best)", url="https://hnrss.org/best?points=300", kind="rss", section="magazine",
         categories=["technology", "cyber"], language="en", reliability=0.6),
    dict(id="arstechnica", name="Ars Technica", url="https://feeds.arstechnica.com/arstechnica/index", kind="rss", section="magazine",
         categories=["technology", "cyber"], language="en", reliability=0.85),

    # ---- Cyber ----
    dict(id="krebs", name="KrebsOnSecurity", url="https://krebsonsecurity.com/feed/", kind="rss", section="magazine",
         categories=["cyber", "fraud"], language="en", reliability=0.9),
    dict(id="bleeping", name="BleepingComputer", url="https://www.bleepingcomputer.com/feed/", kind="rss", section="magazine",
         categories=["cyber"], language="en", reliability=0.8),
    dict(id="therecord", name="The Record", url="https://therecord.media/feed", kind="rss", section="magazine",
         categories=["cyber", "intelligence"], language="en", reliability=0.85),

    # ---- Jokes ----
    # Hebrew jokes are published word for word; the English sources are only a fallback (translated) when no Hebrew joke is left.
    dict(id="bdihot", name="אתר הבדיחות", url="https://www.bdihot.co.il/webmasters-json/",
         kind="api_bdihot", section="jokes", categories=["jokes"], language="he", reliability=0.6, extract_full=0, min_interval_sec=1500,
         usage_terms="free random-joke feed offered to site owners and developers (bdihot.co.il/webmasters); link back requested"),
    dict(id="jokeapi", name="JokeAPI", url="https://v2.jokeapi.dev/joke/Programming,Misc,Pun?blacklistFlags=nsfw,religious,political,racist,sexist,explicit&type=single&amount=10",
         kind="api_jokeapi", section="jokes", categories=["jokes"], language="en", reliability=0.5, extract_full=0,
         usage_terms="JokeAPI - free, MIT licensed, safe-mode filters applied"),
    dict(id="icanhazdadjoke", name="icanhazdadjoke", url="https://icanhazdadjoke.com/search?limit=30&page={page}",
         kind="api_icanhazdadjoke", section="jokes", categories=["jokes"], language="en", reliability=0.5, extract_full=0,
         usage_terms="free API, attribution requested"),

    # ---- On this day ----
    dict(id="wikimedia_onthisday", name="Wikipedia - On this day", url="https://api.wikimedia.org/feed/v1/wikipedia/en/onthisday/events/{mm}/{dd}",
         kind="api_wikimedia_onthisday", section="history", categories=["history"], language="en", reliability=0.75, extract_full=0,
         usage_terms="CC BY-SA - attribution to Wikipedia"),
]


def seed_sources() -> None:
    conn = connect()
    for s in DEFAULT_SOURCES:
        row = conn.execute("SELECT id FROM sources WHERE id=?", (s["id"],)).fetchone()
        if row:
            continue
        conn.execute(
            """INSERT INTO sources(id,name,url,kind,section,categories,language,reliability,extract_full,enabled,min_interval_sec,usage_terms)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
            (s["id"], s["name"], s["url"], s["kind"], s["section"], json.dumps(s["categories"]), s["language"],
             s.get("reliability", 0.7), s.get("extract_full", 1), s.get("enabled", 1), s.get("min_interval_sec", 600),
             s.get("usage_terms", "headline+summary from RSS; full text only where publicly accessible; always cited")),
        )
    conn.commit()


def list_sources(section: str | None = None, enabled_only: bool = True) -> list[dict]:
    q = "SELECT * FROM sources WHERE 1=1"
    args: list = []
    if section:
        q += " AND section=?"
        args.append(section)
    if enabled_only:
        q += " AND enabled=1"
    rows = connect().execute(q, args).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["categories"] = json.loads(d["categories"])
        out.append(d)
    return out


def mark_result(source_id: str, ok: bool, items: int = 0, ms: float = 0.0, error: str = "") -> None:
    conn = connect()
    now = time.time()
    if ok:
        conn.execute(
            """UPDATE sources SET last_success=?, last_fetch=?, fail_streak=0, last_error=NULL,
               items_collected=items_collected+?, avg_response_ms=COALESCE(avg_response_ms*0.7+?*0.3, ?) WHERE id=?""",
            (now, now, items, ms, ms, source_id),
        )
    else:
        conn.execute(
            "UPDATE sources SET last_failure=?, last_fetch=?, fail_streak=fail_streak+1, last_error=? WHERE id=?",
            (now, now, error[:500], source_id),
        )
    conn.commit()
