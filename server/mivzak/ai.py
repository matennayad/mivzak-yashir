"""AI provider layer: any OpenAI-compatible chat endpoint (default Gemini). Switch provider/model via env only.

Features: JSON output with structural validation, retries with fallback models, per-call token/cost accounting,
daily/monthly budget guard, per-run call cap (no unbounded loops).
"""
from __future__ import annotations

import json
import re
import threading
import time
from dataclasses import dataclass

import httpx

from .config import settings
from .db import connect, log

# USD per 1M tokens (input, output). Rough list prices; editable via env AI_PRICES='{"model":[in,out]}'.
PRICES = {
    "gemini-3.5-flash-lite": (0.10, 0.40),
    "gemini-3.5-flash": (0.30, 2.50),
    "gemini-2.5-flash": (0.30, 2.50),
    "gemini-2.5-flash-lite": (0.10, 0.40),
    "gemini-flash-latest": (0.30, 2.50),
}
try:
    import os
    PRICES.update({k: tuple(v) for k, v in json.loads(os.environ.get("AI_PRICES", "{}")).items()})
except Exception:
    pass


class BudgetExceeded(RuntimeError):
    pass


class AIError(RuntimeError):
    pass


@dataclass
class RunBudget:
    max_calls: int
    calls: int = 0
    lock: threading.Lock = threading.Lock()

    def take(self) -> None:
        with self.lock:
            if self.calls >= self.max_calls:
                raise BudgetExceeded(f"AI call cap for this run reached ({self.max_calls})")
            self.calls += 1

    def give_back(self) -> None:
        """A call refused at once with a rate limit, answered by switching keys, doesn't count toward the cap."""
        with self.lock:
            self.calls = max(0, self.calls - 1)


def spent_usd(since: float) -> float:
    row = connect().execute("SELECT COALESCE(SUM(cost_usd),0) FROM ai_usage WHERE ts>=?", (since,)).fetchone()
    return float(row[0])


def _check_budget() -> None:
    now = time.time()
    day = spent_usd(now - 86400)
    month = spent_usd(now - 30 * 86400)
    if day >= settings.ai_daily_budget_usd:
        raise BudgetExceeded(f"daily AI budget reached (${day:.2f})")
    if month >= settings.ai_monthly_budget_usd:
        raise BudgetExceeded(f"monthly AI budget reached (${month:.2f})")


def _record(task: str, model: str, usage: dict, ok: bool, ms: int) -> None:
    pin, pout = PRICES.get(model, (0.5, 2.5))
    pt, ct = int(usage.get("prompt_tokens", 0) or 0), int(usage.get("completion_tokens", 0) or 0)
    cost = pt / 1e6 * pin + ct / 1e6 * pout
    conn = connect()
    conn.execute("INSERT INTO ai_usage(ts,task,model,prompt_tokens,completion_tokens,cost_usd,ok,ms) VALUES(?,?,?,?,?,?,?,?)",
                 (time.time(), task, model, pt, ct, cost, int(ok), ms))
    conn.commit()


_HEB = "\u0590-\u05FF"
# A plain " between two Hebrew letters is a Hebrew abbreviation (צה"ל, ארה"ב) that the model forgot to escape.
_HEB_QUOTE = re.compile(rf'(?<=[{_HEB}])"(?=[{_HEB}])')
_TRAILING_COMMA = re.compile(r",\s*([}\]])")
JSON_HINT = '\nחשוב: ב-JSON, קיצורים בעברית כותבים עם ״ (גרשיים) ולא עם " רגיל, למשל צה״ל, ארה״ב.'


def _repair(text: str) -> str:
    return _TRAILING_COMMA.sub(r"\1", _HEB_QUOTE.sub("״", text))


def _parse_json(text: str):
    text = text.strip()
    m = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    if m:
        text = m.group(1).strip()
    start = min([i for i in (text.find("{"), text.find("[")) if i >= 0], default=-1)
    end = max(text.rfind("}"), text.rfind("]"))
    tries = [text, _repair(text)]
    if start >= 0 and end > start:
        tries += [text[start:end + 1], _repair(text[start:end + 1])]
    err: json.JSONDecodeError | None = None
    for t in tries:
        try:
            return json.loads(t)
        except json.JSONDecodeError as e:
            err = err or e
    raise err


_key_lock = threading.Lock()
_active_key = 0              # index into _keys() of the key in use
_cooldown: dict[int, float] = {}   # key index -> time until which it is skipped (rate limit / quota); inf = rejected key


def _keys() -> list[str]:
    return [k for k in ([settings.ai_api_key.strip()] + settings.ai_extra_keys) if k] or ["proxy-injected"]


def _current_key() -> str:
    keys = _keys()
    with _key_lock:
        return keys[_active_key % len(keys)]


def _key_failed(status: int, body: str) -> bool:
    """On a rejected key or a rate limit, move to the next usable key. True when there is one to try."""
    global _active_key
    keys = _keys()
    bad_key = status in (401, 403) or (status == 400 and "api key" in body.lower())
    if not (bad_key or status == 429) or len(keys) < 2:
        return False
    now = time.time()
    with _key_lock:
        cur = _active_key % len(keys)
        _cooldown[cur] = float("inf") if bad_key else now + 65
        for step in range(1, len(keys)):
            nxt = (cur + step) % len(keys)
            if _cooldown.get(nxt, 0) <= now:
                _active_key = nxt
                break
        else:
            return False  # every key is resting or rejected: fall back to the normal wait-and-retry
    log("ai", f"AI key {cur + 1} {'rejected' if bad_key else 'hit its limit'} (HTTP {status}), using key {nxt + 1} of {len(keys)}", "warn")
    return True


def chat_json(task: str, system: str, user: str, *, model: str | None = None, budget: RunBudget | None = None,
              temperature: float = 0.4, max_tokens: int = 8192, validate=None, timeout: float = 180.0):
    """Call the model and return parsed JSON. `validate(obj)` may raise ValueError to trigger a retry."""
    models = [model or settings.model_main] + [m for m in settings.model_fallbacks if m != (model or settings.model_main)]
    last_err: Exception | None = None
    for attempt, m in enumerate(models[:4]):
        retry = switches = 0
        while retry < 3:
            if budget:
                budget.take()
            _check_budget()
            t0 = time.time()
            try:
                r = httpx.post(
                    settings.ai_base_url.rstrip("/") + "/chat/completions",
                    headers={"Authorization": f"Bearer {_current_key()}"},
                    json={
                        "model": m,
                        "messages": [{"role": "system", "content": system + JSON_HINT}, {"role": "user", "content": user}],
                        "temperature": temperature,
                        "max_tokens": max_tokens,
                        "response_format": {"type": "json_object"},
                    },
                    timeout=timeout,
                )
                ms = int((time.time() - t0) * 1000)
                if r.status_code >= 400 and switches < len(_keys()) and _key_failed(r.status_code, r.text):
                    _record(task, m, {}, False, ms)
                    last_err = AIError(f"{m}: HTTP {r.status_code} (key switched)")
                    switches += 1
                    if budget:
                        budget.give_back()
                    continue  # same model, next key; not counted as a retry
                if r.status_code == 429 or r.status_code >= 500:
                    retry += 1
                    _record(task, m, {}, False, ms)
                    last_err = AIError(f"{m}: HTTP {r.status_code} {r.text[:200]}")
                    time.sleep((4, 10, 20)[retry - 1])
                    continue
                if r.status_code >= 400:
                    _record(task, m, {}, False, ms)
                    last_err = AIError(f"{m}: HTTP {r.status_code} {r.text[:300]}")
                    break  # try next model
                data = r.json()
                _record(task, m, data.get("usage") or {}, True, ms)
                choice = data["choices"][0]
                content = choice["message"].get("content") or ""
                if choice.get("finish_reason") == "length":
                    raise ValueError(f"answer cut off at max_tokens={max_tokens} ({len(content)} chars)")
                obj = _parse_json(content)
                if validate:
                    validate(obj)
                return obj
            except (BudgetExceeded,):
                raise
            except (httpx.HTTPError, json.JSONDecodeError, ValueError, KeyError, TypeError, AttributeError) as e:
                retry += 1
                last_err = e
                around = ""
                if isinstance(e, json.JSONDecodeError):
                    around = " near: " + e.doc[max(0, e.pos - 60):e.pos + 20].replace("\n", " ")
                log("ai", f"{task} attempt with {m} failed: {e}{around}", "warn")
                continue
    raise AIError(f"{task} failed: {last_err}")


def listed(res, key: str) -> list:
    """The list under `key` in a model answer, also when the model returned a bare list or renamed the key."""
    if isinstance(res, list):
        found = res
    elif isinstance(res, dict):
        found = res[key] if isinstance(res.get(key), list) else next((v for v in res.values() if isinstance(v, list)), [])
    else:
        found = []
    return [x for x in found if isinstance(x, dict)]


def usage_summary() -> dict:
    conn = connect()
    now = time.time()
    rows = conn.execute("SELECT task, model, COUNT(*) n, SUM(prompt_tokens) pt, SUM(completion_tokens) ct, SUM(cost_usd) c, "
                        "SUM(1-ok) fails FROM ai_usage WHERE ts>=? GROUP BY task, model ORDER BY c DESC", (now - 86400,)).fetchall()
    return {
        "today_usd": round(spent_usd(now - 86400), 4),
        "month_usd": round(spent_usd(now - 30 * 86400), 4),
        "daily_budget": settings.ai_daily_budget_usd,
        "monthly_budget": settings.ai_monthly_budget_usd,
        "by_task": [dict(r) for r in rows],
    }
