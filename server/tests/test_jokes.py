"""Hebrew jokes: collected as they are, judged by id only, published word for word, adult ones allowed. No real HTTP."""
import sys, tempfile


def _load(monkeypatch):
    monkeypatch.setenv("MIVZAK_DATA_DIR", tempfile.mkdtemp())
    monkeypatch.setenv("MIVZAK_NO_BACKGROUND", "1")
    for m in [m for m in list(sys.modules) if m.startswith("mivzak")]:
        del sys.modules[m]
    from mivzak import collect, editor_magazine, sources
    sources.seed_sources()
    monkeypatch.setattr(collect.time, "sleep", lambda s: None)
    return collect, editor_magazine, sources


class R:
    status_code = 200

    def __init__(self, j):
        self._j = j

    def raise_for_status(self):
        pass

    def json(self):
        return self._j


def _collect(monkeypatch, collect, sources, jokes):
    it = iter(jokes)

    def fetch(url, client, retries=3, headers=None):
        n, text = next(it, (0, "חוזרת"))
        return R({"joke": {"title": f"כותרת {n}", "content": text, "url": f"https://www.bdihot.co.il/{n}/"}})
    monkeypatch.setattr(collect, "fetch", fetch)
    return collect.collect_bdihot(next(s for s in sources.list_sources("jokes") if s["id"] == "bdihot"), None)


def test_adult_jokes_pass_but_not_about_minors(monkeypatch):
    _load(monkeypatch)
    from mivzak.content_policy import joke_reject_reason, prefilter_reason
    adult = "שתי זונות וכומר נכנסים לבר ומדברים על סקס"
    assert joke_reject_reason(adult) is None
    assert prefilter_reason("כתבה על הריון ופוריות")  # the rest of the edition keeps its rules
    assert joke_reject_reason("תלמיד שואל את המורה על פעילות מינית")
    assert joke_reject_reason("הילד שאל את אבא מה השעה") is None


def test_verbatim_and_no_repeat(monkeypatch):
    collect, mag, sources = _load(monkeypatch)
    raw = 'שאלה: "מה   ההבדל?"\r\n\r\nתשובה: &quot;אין, חתיכת זין...&quot;'
    good = 'שאלה: "מה ההבדל?"\nתשובה: "אין, חתיכת זין..."'
    n = _collect(monkeypatch, collect, sources, [(1, raw), (2, "בדיחה חלשה מאוד"), (3, "א" * 2000), (0, "חוזרת")])
    assert n == 3  # the long one is skipped, the repeated one is stored once
    prompts = []

    def chat(task, system, user, **k):
        prompts.append(system + user)
        import re
        ids = re.findall(r"<source>#(\d+): (.*)", user)
        return {"jokes": [{"id": f"#{i}", "score": 9 if t.startswith("שאלה") else 3, "text_he": "טקסט שהמודל המציא"} for i, t in ids]}
    monkeypatch.setattr(mag, "chat_json", chat)
    out = mag._jokes(None)
    assert [j["text"] for j in out] == [good]
    assert "אין לכלול תוכן בנושאי מין" not in prompts[0]
    from mivzak import edition
    ed = edition.assemble("daily", None, {"sections": {"jokes": out}})
    assert ed["magazine"]["sections"][0]["items"][0]["body"] == good.split("\n")
    edition.save(ed, None, {"sections": {"jokes": out}})
    assert mag._hebrew_jokes(None) == []


def test_failed_batch_keeps_the_rest(monkeypatch):
    collect, mag, sources = _load(monkeypatch)
    names = ["חתול", "כלב", "עורך דין", "רופא"]
    _collect(monkeypatch, collect, sources, [(i + 1, f"בדיחה על {w}") for i, w in enumerate(names)])
    monkeypatch.setattr(mag, "JOKES_BATCH", 1)

    def chat(task, system, user, **k):
        if "רופא" in user:
            raise RuntimeError("blocked")
        return {"jokes": [{"id": user.split("#")[1].split(":")[0], "score": 8}]}
    monkeypatch.setattr(mag, "chat_json", chat)
    assert mag._judge_hebrew_jokes(None) == 4  # 3 jokes + the filler; the refused one stays unjudged


def test_judging_does_not_lock_the_database(monkeypatch):
    """The AI layer records every call from its own thread; saving scores must not hold the write lock meanwhile (edition 1011)."""
    import time
    collect, mag, sources = _load(monkeypatch)
    from mivzak.db import connect
    _collect(monkeypatch, collect, sources, [(i + 1, f"בדיחה {w}") for i, w in enumerate(["חתול", "כלב", "רופא", "נהג", "טבח", "דייג"])])
    monkeypatch.setattr(mag, "JOKES_BATCH", 1)
    monkeypatch.setattr(mag.settings, "ai_concurrency", 2)

    def chat(task, system, user, **k):
        jid = int(user.split("#")[1].split(":")[0])
        c = connect()
        c.execute("PRAGMA busy_timeout=300")
        time_wait.wait(0.05 * (jid % 3))
        c.execute("INSERT INTO ai_usage(ts, task) VALUES(?,?)", (time.time(), task))
        c.commit()
        return {"jokes": [{"id": jid, "score": 8}]}
    import threading
    time_wait = threading.Event()
    monkeypatch.setattr(mag, "chat_json", chat)
    assert mag._judge_hebrew_jokes(None) == 7
    assert connect().execute("SELECT COUNT(*) FROM ai_usage").fetchone()[0] == 7


def test_a_jokes_failure_keeps_the_magazine(monkeypatch):
    _, mag, _ = _load(monkeypatch)

    def boom(budget):
        raise RuntimeError("down")
    monkeypatch.setattr(mag, "_hebrew_jokes", boom)
    assert mag._jokes(None) == []
