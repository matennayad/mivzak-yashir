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


def _parse_json(text: str):
    text = text.strip()
    m = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    if m:
        text = m.group(1).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        start = min([i for i in (text.find("{"), text.find("[")) if i >= 0], default=-1)
        if start >= 0:
            end = max(text.rfind("}"), text.rfind("]"))
            return json.loads(text[start:end + 1])
        raise


def chat_json(task: str, system: str, user: str, *, model: str | None = None, budget: RunBudget | None = None,
              temperature: float = 0.4, max_tokens: int = 8192, validate=None, timeout: float = 180.0):
    """Call the model and return parsed JSON. `validate(obj)` may raise ValueError to trigger a retry."""
    models = [model or settings.model_main] + [m for m in settings.model_fallbacks if m != (model or settings.model_main)]
    last_err: Exception | None = None
    for attempt, m in enumerate(models[:4]):
        for retry in range(3):
            if budget:
                budget.take()
            _check_budget()
            t0 = time.time()
            try:
                r = httpx.post(
                    settings.ai_base_url.rstrip("/") + "/chat/completions",
                    headers={"Authorization": f"Bearer {settings.ai_api_key or 'proxy-injected'}"},
                    json={
                        "model": m,
                        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
                        "temperature": temperature,
                        "max_tokens": max_tokens,
                        "response_format": {"type": "json_object"},
                    },
                    timeout=timeout,
                )
                ms = int((time.time() - t0) * 1000)
                if r.status_code == 429 or r.status_code >= 500:
                    _record(task, m, {}, False, ms)
                    last_err = AIError(f"{m}: HTTP {r.status_code} {r.text[:200]}")
                    time.sleep((4, 10, 20)[retry])
                    continue
                if r.status_code >= 400:
                    _record(task, m, {}, False, ms)
                    last_err = AIError(f"{m}: HTTP {r.status_code} {r.text[:300]}")
                    break  # try next model
                data = r.json()
                _record(task, m, data.get("usage") or {}, True, ms)
                content = data["choices"][0]["message"].get("content") or ""
                obj = _parse_json(content)
                if validate:
                    validate(obj)
                return obj
            except (BudgetExceeded,):
                raise
            except (httpx.HTTPError, json.JSONDecodeError, ValueError, KeyError) as e:
                last_err = e
                log("ai", f"{task} attempt with {m} failed: {e}", "warn")
                continue
    raise AIError(f"{task} failed: {last_err}")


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
