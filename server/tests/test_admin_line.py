"""Admin over the phone line: role checks, status, friend codes, enable/disable. Simulated Yemot calls, no AI."""
import os, sys, tempfile


def _env(monkeypatch):
    monkeypatch.setenv("MIVZAK_DATA_DIR", tempfile.mkdtemp())
    monkeypatch.setenv("MIVZAK_NO_BACKGROUND", "1")
    monkeypatch.setenv("LINE_SECRET", "t")
    monkeypatch.delenv("YEMOT_TOKEN", raising=False)
    monkeypatch.delenv("ADMIN_DEVICES", raising=False)
    for m in [m for m in list(sys.modules) if m.startswith("mivzak")]:
        del sys.modules[m]
    from mivzak import line, wire
    return line, wire


class Call:
    """One phone call against line.handle; decodes each control segment the server plays."""
    n = 0

    def __init__(self, line, wire):
        Call.n += 1
        self.line, self.wire, self.id, self.step = line, wire, f"c{Call.n}", 0
        self.send(None)

    def send(self, digits):
        p = {"ApiCallId": self.id, "ApiPhone": "0500000000"}
        if digits is not None:
            self.step += 1
            p[f"P{self.step}"] = digits
        r = self.line.handle(p)
        files = [x for x in r.split("=")[1].split(".") if x.startswith("f-")]
        name = files[-1].removeprefix("f-") if files else ""
        self.last = name
        return r

    def control(self, digits):
        self.send(digits)
        data = self.line.fasttone_bytes[self.last]
        meta, obj = self.wire.parse_segment(data)
        return obj


def _capture(line, monkeypatch):
    line.fasttone_bytes = {}
    real = line.fasttone.encode_bytes_wav

    def enc(data, sym, only=None):
        return real(data, sym, only)
    orig_control = line._control

    def control(s, obj, edition_no=0):
        r = orig_control(s, obj, edition_no)
        seg = line.wire.control_segment({"v": line.PROTOCOL_VERSION, **obj}, edition_no)
        line.fasttone_bytes[r.split("=")[1].split(".")[-1].removeprefix("f-")] = seg.to_bytes()
        return r
    monkeypatch.setattr(line, "_control", control)


def test_first_device_is_admin_and_sees_admin(monkeypatch):
    line, wire = _env(monkeypatch)
    _capture(line, monkeypatch)
    line.add_device("phone1", "11112222")
    line.add_device("friendX", "33334444")
    c = Call(line, wire)
    hello = c.control("911112222")
    assert hello["t"] == "hello" and hello["admin"] is True
    st = c.control("8801")
    assert st["t"] == "admin" and st["ok"] and st["devices"] == 2 and "next_daily" in st

    f = Call(line, wire)
    hello = f.control("933334444")
    assert hello["admin"] is False
    no = f.control("8801")
    assert no["t"] == "error" and no["code"] == "not_admin"


def test_friend_code_list_disable(monkeypatch):
    line, wire = _env(monkeypatch)
    _capture(line, monkeypatch)
    line.add_device("phone1", "11112222")
    c = Call(line, wire)
    c.control("911112222")
    new = c.control("8811")
    assert new["ok"] and new["id"] == "friend1" and len(new["code"]) == 8
    lst = c.control("8810")
    assert [d["id"] for d in lst["devices"]] == ["phone1", "friend1"] and lst["devices"][0]["admin"]
    assert not c.control("881201")["ok"]          # the admin phone can't be disabled
    assert c.control("881202")["ok"]
    f = Call(line, wire)
    assert f.control("9" + new["code"])["code"] == "auth"   # disabled
    assert c.control("881302")["ok"]
    f2 = Call(line, wire)
    assert f2.control("9" + new["code"])["t"] == "hello"


def test_admin_devices_env_and_migration(monkeypatch):
    line, wire = _env(monkeypatch)
    from mivzak.db import connect
    conn = connect()
    import time
    conn.execute("INSERT INTO devices(id,key_hash,phones,enabled,created_at,role) VALUES('a','x','[]',1,?, 'user')", (time.time(),))
    conn.commit()
    assert not line.is_admin("a")
    monkeypatch.setenv("ADMIN_DEVICES", "a")
    assert line.is_admin("a")


def test_existing_database_gets_oldest_device_as_admin(monkeypatch):
    import sqlite3, time
    d = tempfile.mkdtemp()
    monkeypatch.setenv("MIVZAK_DATA_DIR", d)
    for m in [m for m in list(sys.modules) if m.startswith("mivzak")]:
        del sys.modules[m]
    from mivzak.config import settings
    old = sqlite3.connect(settings.db_path)
    old.execute("CREATE TABLE devices (id TEXT PRIMARY KEY, key_hash TEXT NOT NULL, phones TEXT, enabled INTEGER NOT NULL DEFAULT 1, created_at REAL NOT NULL, last_seen REAL)")
    old.execute("INSERT INTO devices VALUES('phone1','h','[]',1,?,NULL)", (time.time() - 100,))
    old.execute("INSERT INTO devices VALUES('other','h2','[]',1,?,NULL)", (time.time(),))
    old.commit(); old.close()
    from mivzak import line
    assert line.is_admin("phone1") and not line.is_admin("other")


def test_weather_over_the_line_for_any_device(monkeypatch):
    line, wire = _env(monkeypatch)
    _capture(line, monkeypatch)
    from mivzak import weather
    monkeypatch.setattr(weather, "lookup", lambda city: {"t": "weather", "ok": True, "city": city, "temp": 20, "code": 0, "day": True, "days": []})
    line.add_device("phone1", "11112222")
    line.add_device("friend1", "33334444")
    f = Call(line, wire)
    f.control("933334444")
    o = f.control("89" + weather.encode_city("בני ברק"))
    assert o["t"] == "weather" and o["city"] == "בני ברק" and o["temp"] == 20


def test_person_without_app_hears_why(monkeypatch):
    from mivzak import line
    line._sessions.clear()
    call = {"ApiCallId": "human1", "ApiPhone": "0500000000"}
    first = line.handle(dict(call))
    assert first.startswith("read=")
    r = ""
    for n in range(1, 4):
        r = line.handle({**call, f"P{n}": "None"})
    assert r.startswith("id_list_message=t-") and "." not in r.split("t-", 1)[1].split("&")[0]
    line._sessions.clear()
    line.handle(dict(call, ApiCallId="human2"))
    bad = line.handle({"ApiCallId": "human2", "ApiPhone": "0500000000", "P1": "9123456"})
    assert ".t-קוד המכשיר שגוי" in bad and bad.startswith("read=f-")


def test_add_device_over_the_line_and_friend_limits(tmp_path, monkeypatch):
    from mivzak import admin_line, line, weather
    c = line.connect()
    c.execute("DELETE FROM devices WHERE id IN ('boss','יוסי') OR id LIKE 'friend%'")
    c.execute("DELETE FROM devices WHERE key_hash IN (?,?,?)", tuple(line.key_hash(k) for k in ("11112222", "33334444", "55556666")))
    c.commit()
    line.add_device("boss", "11112222", role="admin")
    name = weather.encode_city("יוסי")
    r = admin_line.handle("14", "08" + "33334444" + "10" + "0501234567" + name, "boss")
    assert r["ok"] and r["id"] == "יוסי"
    assert line.check_device("33334444", "0501234567") == "יוסי"
    assert line.check_device("33334444", "0509999999") is None       # other phone
    assert not line.is_admin("יוסי")
    again = admin_line.handle("14", "08" + "33334444" + "00" + name, "boss")
    assert not again["ok"]                                              # same name
    dup = admin_line.handle("14", "08" + "11112222" + "00", "boss")
    assert not dup["ok"] and "בשימוש" in dup["msg"]                    # code taken
    auto = admin_line.handle("14", "08" + "55556666" + "00", "boss")
    assert auto["ok"] and auto["id"].startswith("friend")
    bad = admin_line.handle("14", "03" + "123" + "00", "boss")
    assert not bad["ok"]
    # a friend may not create jobs over the line
    line._sessions.clear()
    call = {"ApiCallId": "fr1", "ApiPhone": "0501234567"}
    line.handle(dict(call))
    line.handle({**call, "P1": "933334444"})
    r = line.handle({**call, "P2": "5123456"})
    assert r.startswith("read=f-")
    assert not line.connect().execute("SELECT 1 FROM jobs WHERE device='יוסי'").fetchone()


def test_damaged_control_reply_is_sent_again():
    from mivzak import line
    line._sessions.clear()
    c = line.connect(); c.execute("DELETE FROM devices WHERE key_hash=?", (line.key_hash("77778888"),)); c.commit()
    line.add_device("ctl1", "77778888", role="user")
    call = {"ApiCallId": "ctl", "ApiPhone": "0500000000"}
    line.handle(dict(call))
    hello = line.handle({**call, "P1": "977778888"})
    again = line.handle({**call, "P2": "40102"})
    assert again.startswith("read=f-mvr") and again != hello
