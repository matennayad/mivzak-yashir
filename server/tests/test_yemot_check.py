from mivzak import yemot_check as yc


class R:
    def __init__(self, j): self._j = j
    def json(self): return self._j


def test_link_described_without_secret():
    d = yc.describe_link("https://srv.up.railway.app/yemot?k=SECRET123", "srv.up.railway.app", "SECRET123")
    assert "SECRET123" not in d and "points here: yes" in d and "secret matches: yes" in d
    d = yc.describe_link("https://old.example.com/yemot?k=x", "srv.up.railway.app", "SECRET123")
    assert "points here: no" in d and "secret matches: no" in d and "x" not in d.split("k=")[1][:8].replace("missing", "").replace("present", "")


def test_check_hides_token_and_secrets(monkeypatch):
    monkeypatch.setenv("YEMOT_TOKEN", "TOK-ABC")
    monkeypatch.setenv("YEMOT_EXT", "6")
    monkeypatch.setenv("RAILWAY_PUBLIC_DOMAIN", "srv.up.railway.app")
    monkeypatch.setenv("YEMOT_PATH_SECRET", "S3CR3T")
    calls = []

    def get(name, params):
        calls.append(name)
        if name == "GetSession":
            return R({"responseStatus": "OK", "username": "0771234567"})
        return R({"responseStatus": "OK", "contents": "type=api\napi_link=https://other.app/yemot?k=S3CR3T\napi_token=zzz\napi_add_0=k=S3CR3T\n"})

    out = yc.check(get)
    text = "\n".join(out)
    assert "TOK-ABC" not in text and "S3CR3T" not in text and "zzz" not in text
    assert "type=api" in text and "points here: no" in text and "secret matches: yes" in text
    assert "0771234567" in text
    assert calls == ["GetSession", "GetTextFile", "GetTextFile"]
