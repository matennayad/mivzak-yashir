"""SQLite storage (persistent file under data_dir). WAL mode, one connection per thread."""
from __future__ import annotations

import json
import sqlite3
import threading
import time
from contextlib import contextmanager
from pathlib import Path

from .config import settings

SCHEMA = """
PRAGMA journal_mode=WAL;
CREATE TABLE IF NOT EXISTS kv (key TEXT PRIMARY KEY, value TEXT);

CREATE TABLE IF NOT EXISTS sources (
  id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  url TEXT NOT NULL,
  kind TEXT NOT NULL,            -- rss | api_wikimedia_onthisday | api_jokeapi | api_icanhazdadjoke | api_bdihot | api_hn
  section TEXT NOT NULL,         -- news | magazine | jokes | history
  categories TEXT NOT NULL,      -- json list
  language TEXT NOT NULL,
  reliability REAL NOT NULL DEFAULT 0.7,
  extract_full INTEGER NOT NULL DEFAULT 1,
  enabled INTEGER NOT NULL DEFAULT 1,
  min_interval_sec INTEGER NOT NULL DEFAULT 600,
  usage_terms TEXT,
  cost TEXT DEFAULT 'free',
  last_success REAL, last_failure REAL, last_error TEXT,
  fail_streak INTEGER NOT NULL DEFAULT 0,
  items_collected INTEGER NOT NULL DEFAULT 0,
  avg_quality REAL, avg_response_ms REAL,
  last_fetch REAL, etag TEXT, last_modified TEXT
);

CREATE TABLE IF NOT EXISTS articles (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  source_id TEXT NOT NULL,
  url TEXT NOT NULL UNIQUE,
  title TEXT NOT NULL,
  summary TEXT,
  body TEXT,
  language TEXT,
  published_at REAL,
  updated_at REAL,
  collected_at REAL NOT NULL,
  category TEXT,
  tags TEXT,
  entities TEXT,
  reliability REAL,
  importance REAL,
  interest REAL,
  score REAL,
  event_id TEXT,
  verification TEXT DEFAULT 'unverified',
  editions TEXT DEFAULT '[]',
  usage_terms TEXT,
  extract_status TEXT DEFAULT 'none',   -- none | ok | failed | summary_only
  fingerprint TEXT,
  rejected_reason TEXT
);
CREATE INDEX IF NOT EXISTS idx_articles_collected ON articles(collected_at);
CREATE INDEX IF NOT EXISTS idx_articles_fp ON articles(fingerprint);

CREATE TABLE IF NOT EXISTS sent_history (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  kind TEXT NOT NULL,          -- news_event | magazine_story | fact | joke | aviation | history_event
  fingerprint TEXT NOT NULL,
  title TEXT,
  key_facts TEXT,
  edition_id TEXT,
  sent_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_sent_kind ON sent_history(kind, fingerprint);

CREATE TABLE IF NOT EXISTS editions (
  id TEXT PRIMARY KEY,
  kind TEXT NOT NULL,          -- daily | on_demand
  status TEXT NOT NULL,        -- building | ready | failed | withdrawn
  created_at REAL NOT NULL,
  ready_at REAL,
  json TEXT,                   -- full edition document
  stats TEXT,
  error TEXT
);

CREATE TABLE IF NOT EXISTS jobs (
  id TEXT PRIMARY KEY,
  kind TEXT NOT NULL,          -- on_demand_news | daily
  client_request_id TEXT,
  status TEXT NOT NULL,        -- queued | running | ready | failed | cancelled
  created_at REAL NOT NULL,
  started_at REAL, finished_at REAL,
  edition_id TEXT,
  progress TEXT,
  error TEXT,
  attempts INTEGER NOT NULL DEFAULT 0
);


CREATE TABLE IF NOT EXISTS ai_usage (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  ts REAL NOT NULL, task TEXT, model TEXT,
  prompt_tokens INTEGER, completion_tokens INTEGER, cost_usd REAL, ok INTEGER, ms INTEGER
);

CREATE TABLE IF NOT EXISTS transmissions (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  ts REAL NOT NULL, device TEXT, command TEXT, edition_id TEXT, part TEXT,
  chunks_sent INTEGER, bytes_sent INTEGER, ok INTEGER, note TEXT
);

CREATE TABLE IF NOT EXISTS extract_cache (
  url TEXT PRIMARY KEY, body TEXT, status TEXT, ts REAL
);

CREATE TABLE IF NOT EXISTS translate_cache (
  key TEXT PRIMARY KEY, value TEXT, ts REAL
);

CREATE TABLE IF NOT EXISTS run_log (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  ts REAL NOT NULL, run TEXT, level TEXT, message TEXT
);

CREATE TABLE IF NOT EXISTS device_prefs (
  device TEXT PRIMARY KEY, prefs TEXT, updated_at REAL
);
CREATE TABLE IF NOT EXISTS devices (
  id TEXT PRIMARY KEY,           -- short name chosen in admin
  key_hash TEXT NOT NULL,        -- sha256 of the device key (digits typed by the app over DTMF)
  phones TEXT,                   -- optional allowlist of caller numbers (json list); empty = any
  enabled INTEGER NOT NULL DEFAULT 1,
  created_at REAL NOT NULL, last_seen REAL
);
CREATE TABLE IF NOT EXISTS rate_events (
  id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL, subject TEXT NOT NULL, kind TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS rate_events_idx ON rate_events(subject, kind, ts);
"""

# Additive migrations: (table, column, definition). Applied once per database, never destructive.
MIGRATIONS = [
    ("jobs", "device", "TEXT"),
    ("jobs", "num", "INTEGER"),
    ("devices", "role", "TEXT NOT NULL DEFAULT 'user'"),   # 'admin' sees the admin screen in the app
    ("devices", "label", "TEXT"),                          # free text, e.g. the friend's name
]

_local = threading.local()
_init_lock = threading.Lock()
_initialized: set[str] = set()


def connect(path: Path | None = None) -> sqlite3.Connection:
    path = path or settings.db_path
    key = str(path)
    conns = getattr(_local, "conns", None)
    if conns is None:
        conns = _local.conns = {}
    conn = conns.get(key)
    if conn is None:
        conn = sqlite3.connect(key, timeout=30, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA busy_timeout=30000")
        with _init_lock:
            if key not in _initialized:
                conn.executescript(SCHEMA)
                for table, col, definition in MIGRATIONS:
                    cols = {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}
                    if col not in cols:
                        conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} {definition}")
                # First run with roles: the oldest device is the owner's phone, so it becomes the admin.
                if not conn.execute("SELECT 1 FROM devices WHERE role='admin'").fetchone():
                    conn.execute("UPDATE devices SET role='admin' WHERE id=(SELECT id FROM devices ORDER BY created_at LIMIT 1)")
                conn.execute("DROP INDEX IF EXISTS idx_jobs_client")
                conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS jobs_num ON jobs(num)")
                conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS jobs_client_req ON jobs(device, client_request_id)")
                conn.commit()
                _initialized.add(key)
        conns[key] = conn
    return conn


@contextmanager
def tx(conn: sqlite3.Connection | None = None):
    conn = conn or connect()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise


def log(run: str, message: str, level: str = "info") -> None:
    conn = connect()
    conn.execute("INSERT INTO run_log(ts, run, level, message) VALUES (?,?,?,?)", (time.time(), run, level, message[:2000]))
    conn.commit()
    print(f"[{run}] {level}: {message}", flush=True)


def kv_get(key: str, default=None):
    row = connect().execute("SELECT value FROM kv WHERE key=?", (key,)).fetchone()
    return json.loads(row[0]) if row else default


def kv_set(key: str, value) -> None:
    conn = connect()
    conn.execute("INSERT INTO kv(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, json.dumps(value, ensure_ascii=False)))
    conn.commit()
