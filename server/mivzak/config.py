"""Server settings. Everything can be overridden with environment variables.

Secrets (API keys, admin password, line secret) are read ONLY from the environment.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name, default)


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except ValueError:
        return default


def _env_float(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, default))
    except ValueError:
        return default


# Reader interest profile (section 11 of the spec). 1..5
NEWS_INTERESTS: dict[str, int] = {
    "security": 5,      # צבא וביטחון
    "politics": 5,      # פוליטיקה ישראלית
    "aviation": 5,      # תעופה
    "unusual": 5,       # סיפורים מעניינים וחריגים
    "israel": 4,        # חדשות בארץ
    "world": 4,         # חדשות בעולם
    "diplomacy": 3,     # מדיניות ויחסי חוץ
    "crime": 2,         # פלילים ומשפט
    "transport": 2,     # תחבורה
    "haredi": 1,        # העולם החרדי
    "economy": 1,       # כלכלה
    "tech": 3,          # טכנולוגיה (לא בטבלה המקורית - ברירת מחדל בינונית)
    "other": 2,
}

NEWS_CATEGORY_HE: dict[str, str] = {
    "security": "ביטחון",
    "politics": "פוליטיקה",
    "diplomacy": "מדיניות ויחסי חוץ",
    "israel": "בארץ",
    "world": "בעולם",
    "aviation": "תעופה",
    "unusual": "חריג ומעניין",
    "crime": "פלילים ומשפט",
    "transport": "תחבורה",
    "haredi": "העולם החרדי",
    "economy": "כלכלה",
    "tech": "טכנולוגיה",
    "other": "נוספות",
}

# Section 17
MAGAZINE_INTERESTS: dict[str, int] = {
    "intelligence": 5,
    "aviation": 5,
    "mystery": 5,
    "fraud": 5,
    "survival": 5,
    "technology": 5,
    "cyber": 5,
    "escape": 4,
    "history": 4,
    "engineering_failure": 4,
    "general_facts": 1,
    "records_curiosities": 1,
}

# Section 12 / 23 initial weights
NEWS_WEIGHTS = {"public_importance": 0.30, "interest": 0.25, "novelty": 0.20, "reliability": 0.15, "urgency": 0.10}
MAGAZINE_WEIGHTS = {"curiosity": 0.30, "taste": 0.25, "depth": 0.20, "reliability": 0.15, "originality": 0.10}


@dataclass
class Settings:
    data_dir: Path = field(default_factory=lambda: Path(_env("MIVZAK_DATA_DIR", str(Path(__file__).resolve().parent.parent / "data"))))
    timezone: str = _env("MIVZAK_TZ", "Asia/Jerusalem")
    daily_prepare_hour: int = _env_int("DAILY_HOUR", 12)
    daily_prepare_minute: int = _env_int("DAILY_MINUTE", 30)

    # AI provider layer (OpenAI-compatible chat endpoint). Default: Gemini.
    ai_base_url: str = _env("AI_BASE_URL", "https://generativelanguage.googleapis.com/v1beta/openai")
    ai_api_key: str = _env("AI_API_KEY", _env("GEMINI_API_KEY", ""))
    # More keys: AI_API_KEY_2 .. AI_API_KEY_20. The server moves to the next one when a key is rejected or hits its limit.
    ai_extra_keys: list[str] = field(default_factory=lambda: [k for k in (_env(f"AI_API_KEY_{i}", "").strip() for i in range(2, 21)) if k])
    model_cheap: str = _env("AI_MODEL_CHEAP", "gemini-3.5-flash-lite")
    model_main: str = _env("AI_MODEL_MAIN", "gemini-3.5-flash")
    model_fallbacks: list[str] = field(default_factory=lambda: [m for m in _env("AI_MODEL_FALLBACKS", "gemini-3.1-flash-lite,gemini-2.5-flash,gemini-flash-latest").split(",") if m])
    ai_daily_budget_usd: float = _env_float("AI_DAILY_BUDGET_USD", 2.0)
    ai_monthly_budget_usd: float = _env_float("AI_MONTHLY_BUDGET_USD", 30.0)
    ai_max_calls_per_run: int = _env_int("AI_MAX_CALLS_PER_RUN", 120)
    ai_concurrency: int = _env_int("AI_CONCURRENCY", 4)

    # Collection
    http_timeout: float = _env_float("HTTP_TIMEOUT", 15.0)
    user_agent: str = _env("HTTP_USER_AGENT", "MivzakYashirBot/1.0 (+personal offline newspaper; respects robots)")
    max_items_per_source: int = _env_int("MAX_ITEMS_PER_SOURCE", 40)
    news_window_hours: int = _env_int("NEWS_WINDOW_HOURS", 26)
    on_demand_window_hours: int = _env_int("ON_DEMAND_WINDOW_HOURS", 8)

    # Security
    admin_user: str = _env("ADMIN_USER", "admin")
    admin_password: str = _env("ADMIN_PASSWORD", "")
    line_secret: str = _env("LINE_SECRET", "")  # shared secret between phone gateway / app and server

    # Wire
    chunk_target_bytes: int = _env_int("CHUNK_TARGET_BYTES", 6000)

    def __post_init__(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)

    @property
    def db_path(self) -> Path:
        return self.data_dir / "mivzak.db"


settings = Settings()


def load_overrides(conn) -> None:
    """Apply admin-edited weights stored in the DB (settings table)."""
    try:
        row = conn.execute("SELECT value FROM kv WHERE key='news_weights'").fetchone()
        if row:
            NEWS_WEIGHTS.update(json.loads(row[0]))
        row = conn.execute("SELECT value FROM kv WHERE key='magazine_weights'").fetchone()
        if row:
            MAGAZINE_WEIGHTS.update(json.loads(row[0]))
        row = conn.execute("SELECT value FROM kv WHERE key='news_interests'").fetchone()
        if row:
            NEWS_INTERESTS.update(json.loads(row[0]))
    except Exception:
        pass
