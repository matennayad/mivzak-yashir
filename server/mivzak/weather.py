"""Weather for a city, as one small control segment over the line.

The app sends "89<city>#", the city written as HB1 bytes (wire.hb1_encode), 3 decimal digits per byte.
The server finds the city (Open-Meteo geocoding, Hebrew names work) and its weather (Open-Meteo forecast, no key),
and answers {"t":"weather", ...} with numbers only; the app draws the sky (sun, moon, clouds, rain) itself.
"""
from __future__ import annotations

import threading
import time

import httpx

from . import wire
from .db import log

GEO = "https://geocoding-api.open-meteo.com/v1/search"
FORECAST = "https://api.open-meteo.com/v1/forecast"
_cache: dict[str, tuple[float, dict]] = {}
_lock = threading.Lock()
CACHE_SEC = 15 * 60


def decode_city(digits: str) -> str:
    if not digits or len(digits) % 3 or len(digits) > 3 * 40:
        raise ValueError("bad city digits")
    data = bytes(int(digits[i:i + 3]) for i in range(0, len(digits), 3))
    return wire.hb1_decode(data).strip()


def encode_city(city: str) -> str:
    """The app's side, for tests: city -> digits."""
    return "".join(f"{b:03d}" for b in wire.hb1_encode(city))


def _geocode(city: str) -> dict | None:
    for lang in ("he", "en"):
        r = httpx.get(GEO, params={"name": city, "count": 1, "language": lang, "format": "json"}, timeout=10)
        r.raise_for_status()
        res = (r.json() or {}).get("results") or []
        if res:
            return res[0]
    return None


def lookup(city: str) -> dict:
    key = city.strip().lower()
    with _lock:
        hit = _cache.get(key)
        if hit and time.time() - hit[0] < CACHE_SEC:
            return hit[1]
    place = _geocode(city)
    if not place:
        return {"t": "weather", "ok": False, "msg": f"לא נמצאה עיר בשם {city}"}
    r = httpx.get(FORECAST, params={
        "latitude": place["latitude"], "longitude": place["longitude"], "timezone": "auto", "forecast_days": 4,
        "current": "temperature_2m,apparent_temperature,relative_humidity_2m,weather_code,is_day,wind_speed_10m,precipitation",
        "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max,sunrise,sunset",
    }, timeout=10)
    r.raise_for_status()
    j = r.json()
    cur, day = j.get("current") or {}, j.get("daily") or {}
    days = []
    for i, d in enumerate(day.get("time") or []):
        days.append({"d": d, "c": _int(day["weather_code"][i]), "hi": _round(day["temperature_2m_max"][i]),
                     "lo": _round(day["temperature_2m_min"][i]), "p": _int((day.get("precipitation_probability_max") or [0] * 9)[i])})
    out = {"t": "weather", "ok": True,
           "city": place.get("name") or city, "country": place.get("country") or "",
           "at": (cur.get("time") or "")[-5:],
           "temp": _round(cur.get("temperature_2m")), "feels": _round(cur.get("apparent_temperature")),
           "code": _int(cur.get("weather_code")), "day": bool(cur.get("is_day", 1)),
           "wind": _round(cur.get("wind_speed_10m")), "hum": _int(cur.get("relative_humidity_2m")),
           "rain": cur.get("precipitation") or 0,
           "sunrise": ((day.get("sunrise") or [""])[0])[-5:], "sunset": ((day.get("sunset") or [""])[0])[-5:],
           "days": days}
    with _lock:
        _cache[key] = (time.time(), out)
    return out


def handle(digits: str) -> dict:
    try:
        city = decode_city(digits)
    except Exception:
        return {"t": "weather", "ok": False, "msg": "שם העיר לא התקבל. נסו שוב"}
    if not city:
        return {"t": "weather", "ok": False, "msg": "לא נכתבה עיר"}
    try:
        out = lookup(city)
        log("weather", f"{city}: {'ok' if out.get('ok') else 'not found'}")
        return out
    except Exception as e:  # noqa: BLE001
        log("weather", f"{city}: {e}", "error")
        return {"t": "weather", "ok": False, "msg": "שירות מזג האוויר לא זמין כרגע. נסו מאוחר יותר"}


def _round(v) -> int:
    try:
        return int(round(float(v)))
    except (TypeError, ValueError):
        return 0


def _int(v) -> int:
    try:
        return int(v)
    except (TypeError, ValueError):
        return 0
