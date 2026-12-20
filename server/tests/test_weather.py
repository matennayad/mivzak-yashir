"""Weather over the line: city digits round trip, the answer's shape, not-found and errors. No real HTTP."""
import sys, tempfile


def _load(monkeypatch):
    monkeypatch.setenv("MIVZAK_DATA_DIR", tempfile.mkdtemp())
    monkeypatch.setenv("MIVZAK_NO_BACKGROUND", "1")
    for m in [m for m in list(sys.modules) if m.startswith("mivzak")]:
        del sys.modules[m]
    from mivzak import weather
    return weather


class R:
    def __init__(self, j):
        self._j = j

    def raise_for_status(self):
        pass

    def json(self):
        return self._j


GEO = {"results": [{"name": "ירושלים", "country": "ישראל", "latitude": 31.77, "longitude": 35.21}]}
FC = {"current": {"time": "2026-12-21T00:45", "temperature_2m": 7.6, "apparent_temperature": 4.2, "relative_humidity_2m": 88,
                  "weather_code": 63, "is_day": 0, "wind_speed_10m": 14.4, "precipitation": 1.2},
      "daily": {"time": ["2026-12-21", "2026-12-22"], "weather_code": [63, 3], "temperature_2m_max": [11.2, 13.9],
                "temperature_2m_min": [6.1, 7.0], "precipitation_probability_max": [90, 20],
                "sunrise": ["2026-12-21T06:35", "x"], "sunset": ["2026-12-21T16:41", "x"]}}


def test_city_round_trip(monkeypatch):
    w = _load(monkeypatch)
    for c in ["ירושלים", "בני ברק", "Tel Aviv", "מודיעין עילית"]:
        assert w.decode_city(w.encode_city(c)) == c


def test_answer(monkeypatch):
    w = _load(monkeypatch)
    calls = []
    monkeypatch.setattr(w.httpx, "get", lambda url, params, timeout: calls.append(url) or (R(GEO) if url == w.GEO else R(FC)))
    o = w.handle(w.encode_city("ירושלים"))
    assert o["ok"] and o["city"] == "ירושלים" and o["temp"] == 8 and o["code"] == 63 and o["day"] is False
    assert o["days"][1] == {"d": "2026-12-22", "c": 3, "hi": 14, "lo": 7, "p": 20} and o["sunset"] == "16:41"
    w.handle(w.encode_city("ירושלים"))
    assert len(calls) == 2  # second call from the cache
    from mivzak import wire
    assert len(wire.control_segment({"v": 1, **o}).to_bytes()) < 600  # small enough for one quick segment


def test_not_found_and_errors(monkeypatch):
    w = _load(monkeypatch)
    monkeypatch.setattr(w.httpx, "get", lambda url, params, timeout: R({"results": []}))
    o = w.handle(w.encode_city("קקקק"))
    assert not o["ok"] and "לא נמצאה" in o["msg"]
    assert not w.handle("12")["ok"]

    def boom(*a, **k):
        raise RuntimeError("down")
    monkeypatch.setattr(w.httpx, "get", boom)
    assert "לא זמין" in w.handle(w.encode_city("חיפה"))["msg"]
