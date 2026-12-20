"""Read-only check of the Yemot extension at startup: where its ext.ini sends calls, logged without any secret.

It answers one question: does the extension in YEMOT_EXT send its calls to this server? Nothing on the line changes.
"""
from __future__ import annotations

import os
import threading
from urllib.parse import parse_qs, urlparse

from .db import log

BASE = "https://www.call2all.co.il/ym/api/"
SECRET_KEYS = ("token", "password", "pass", "key", "secret")


def describe_link(link: str, own_host: str, own_secret: str) -> str:
    """api_link -> 'host/path, k=present|missing, points here: yes/no, secret matches: yes/no' (no secret values)."""
    u = urlparse(link.strip())
    q = parse_qs(u.query)
    k = (q.get("k") or [""])[0]
    host_ok = bool(own_host) and u.hostname == own_host.lower()
    parts = [f"{u.scheme}://{u.hostname or '?'}{u.path or ''}",
             "k=" + ("present" if k else "missing"),
             "points here: " + ("yes" if host_ok and u.path.rstrip('/') == "/yemot" else "no")]
    if own_secret:
        parts.append("secret matches: " + ("yes" if k == own_secret else "no"))
    return ", ".join(parts)


def safe_lines(text: str, own_host: str, own_secret: str) -> list[str]:
    out = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line or "=" not in line:
            continue
        key, val = line.split("=", 1)
        k = key.strip().lower()
        if k == "api_link":
            out.append("api_link -> " + describe_link(val, own_host, own_secret))
        elif any(s in k for s in SECRET_KEYS) or k.startswith("api_add") or "k=" in val:
            out.append(f"{key.strip()}=(hidden)")
        else:
            out.append(f"{key.strip()}={val.strip()[:80]}")
    return out


def check(get=None) -> list[str]:
    tok, ext = os.environ.get("YEMOT_TOKEN", ""), os.environ.get("YEMOT_EXT", "").strip("/")
    own_host = os.environ.get("RAILWAY_PUBLIC_DOMAIN", "")
    own_secret = os.environ.get("YEMOT_PATH_SECRET", "")
    if not tok:
        return ["no YEMOT_TOKEN"]
    if get is None:
        import httpx
        get = lambda name, params: httpx.get(BASE + name, params=params, timeout=20)  # noqa: E731
    out = [f"YEMOT_EXT={ext or '(empty)'}, own host={own_host or '?'}"]
    try:
        r = get("GetSession", {"token": tok})
        j = r.json()
        st = j.get("responseStatus")
        out.append(f"token: {st}" + ("" if st == "OK" else f" ({str(j.get('message', ''))[:80]})"))
        # Which system the token belongs to (its phone number), to compare with the number the app dials.
        num = next((str(j[f]) for f in ("username", "systemNumber", "phone", "mainDid", "did") if j.get(f)), "")
        if num:
            out.append(f"token system number: {num}")
        else:
            out.append("token system fields: " + ", ".join(sorted(k for k in j if "token" not in k.lower()))[:200])
        if st != "OK":
            return out
    except Exception as e:  # noqa: BLE001
        return out + [f"token check failed: {type(e).__name__}"]
    for e in dict.fromkeys(["", ext, "6"]):
        what = f"ivr2:{e}/ext.ini" if e else "ivr2:/ext.ini"
        e = e or "root"
        try:
            r = get("GetTextFile", {"token": tok, "what": what})
            j = r.json()
            if j.get("responseStatus") != "OK":
                out.append(f"ext {e}: no ext.ini ({str(j.get('message', ''))[:80]})")
                continue
            lines = safe_lines(str(j.get("contents", "")), own_host, own_secret)
            out.append(f"ext {e}: " + ("; ".join(lines) if lines else "ext.ini is empty"))
        except Exception as ex:  # noqa: BLE001
            out.append(f"ext {e}: read failed: {type(ex).__name__}")
    return out


def run_in_background() -> None:
    def go():
        for line in check():
            log("yemot-check", line)
    threading.Thread(target=go, daemon=True, name="yemot-check").start()
