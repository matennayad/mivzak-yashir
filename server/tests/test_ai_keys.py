"""The backup key (AI_API_KEY_2) takes over when the first key is rejected or out of quota. No real AI calls."""
import os, sys, tempfile


class FakeResp:
    def __init__(self, status, body, data=None):
        self.status_code, self.text, self._data = status, body, data
        self.headers = {"content-type": "application/json"}

    def json(self):
        return self._data


def _load(monkeypatch, key2="key-two"):
    monkeypatch.setenv("MIVZAK_DATA_DIR", tempfile.mkdtemp())
    monkeypatch.setenv("AI_API_KEY", "key-one")
    if key2:
        monkeypatch.setenv("AI_API_KEY_2", key2)
    else:
        monkeypatch.delenv("AI_API_KEY_2", raising=False)
    for m in [m for m in list(sys.modules) if m.startswith("mivzak")]:
        del sys.modules[m]
    from mivzak import ai
    return ai


OK = {"choices": [{"message": {"content": '{"ok": 1}'}}], "usage": {"prompt_tokens": 1, "completion_tokens": 1}}


def test_switches_to_backup_on_invalid_key(monkeypatch):
    ai = _load(monkeypatch)
    seen = []

    def post(url, headers, json, timeout):
        seen.append(headers["Authorization"])
        if headers["Authorization"].endswith("key-one"):
            return FakeResp(400, '{"error": {"message": "API key not valid. Please pass a valid API key."}}')
        return FakeResp(200, "", OK)

    monkeypatch.setattr(ai.httpx, "post", post)
    assert ai.chat_json("t", "s", "u") == {"ok": 1}
    assert seen == ["Bearer key-one", "Bearer key-two"]
    assert ai.chat_json("t", "s", "u") == {"ok": 1}
    assert seen[-1] == "Bearer key-two"  # stays on the backup


def test_switches_on_quota(monkeypatch):
    ai = _load(monkeypatch)
    monkeypatch.setattr(ai.time, "sleep", lambda s: None)
    monkeypatch.setattr(ai.httpx, "post", lambda url, headers, json, timeout:
                        FakeResp(429, "quota") if headers["Authorization"].endswith("key-one") else FakeResp(200, "", OK))
    assert ai.chat_json("t", "s", "u") == {"ok": 1}


def test_no_backup_keeps_old_behaviour(monkeypatch):
    ai = _load(monkeypatch, key2=None)
    seen = []

    def post(url, headers, json, timeout):
        seen.append(headers["Authorization"])
        return FakeResp(400, "Please pass a valid API key")

    monkeypatch.setattr(ai.httpx, "post", post)
    try:
        ai.chat_json("t", "s", "u")
        assert False
    except ai.AIError:
        pass
    assert set(seen) == {"Bearer key-one"}


def test_parse_repairs_hebrew_abbreviations(monkeypatch):
    ai = _load(monkeypatch)
    bad = '{"items":[{"id":1,"headline_he":"צה"ל תקף בלבנון","event_key":"ארה"ב ואיראן",}]}'
    o = ai._parse_json(bad)
    assert o["items"][0]["headline_he"] == "צה״ל תקף בלבנון"
    assert o["items"][0]["event_key"] == "ארה״ב ואיראן"
    assert ai._parse_json('```json\n{"a": "ok"}\n```') == {"a": "ok"}


def test_listed_accepts_every_shape(monkeypatch):
    ai = _load(monkeypatch)
    assert ai.listed({"items": [{"id": 1}]}, "items") == [{"id": 1}]
    assert ai.listed([{"id": 1}, "junk"], "facts") == [{"id": 1}]
    assert ai.listed({"results": [{"id": 2}]}, "items") == [{"id": 2}]
    assert ai.listed("nothing", "items") == []
