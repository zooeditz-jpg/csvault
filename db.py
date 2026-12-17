"""SQLite schema + migrations for csvault.

Tables (Phase 0 scope; later phases add columns via migrate()):
  posts       - our published/scheduled reels + status
  scripts     - generated script JSON per post
  references  - extracted *patterns only* from top posts (no reuploads)
  insights    - per-post metrics snapshots (1h/24h/72h, ...)
  slots       - posting-slot stats for the time optimiser
  comments    - funnel state per comment
  dms         - every private reply sent
  events      - append-only audit log of all actions
"""
from __future__ import annotations

import datetime as dt
import sqlite3
import threading

from app.core.config import settings

SCHEMA_V1 = """
CREATE TABLE IF NOT EXISTS posts (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  ig_media_id TEXT UNIQUE,          -- Graph API media id once published
  permalink TEXT,
  title TEXT NOT NULL,              -- internal short label
  pillar TEXT NOT NULL,             -- skill_demo | claude_tips | problem_solution | direct_offer
  status TEXT NOT NULL DEFAULT 'draft',  -- draft|approved|rendering|qa_failed|queued|published|failed|skipped
  caption TEXT,
  hashtags TEXT,                    -- JSON array
  cta_keyword TEXT,
  video_path TEXT,
  cover_path TEXT,
  caption_s3_url TEXT,
  cover_s3_url TEXT,
  container_id TEXT,
  scheduled_at TEXT,               -- ISO8601 UTC
  published_at TEXT,
  error TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS scripts (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  post_id INTEGER NOT NULL REFERENCES posts(id),
  version INTEGER NOT NULL DEFAULT 1,     -- regenerate bumps this
  json TEXT NOT NULL,                    -- validated pydantic dump
  hook_fingerprint TEXT,                  -- for no-repeat check (Phase 2)
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS reference_patterns (  -- named to avoid SQL keyword clash
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  source TEXT NOT NULL,              -- business_discovery | hashtag | swipe_file
  source_ref TEXT,                   -- username or hashtag
  external_media_id TEXT,             -- for dedupe, never used to fetch media
  hook_type TEXT,                    -- question|number|contrast|mistake|story
  first_line_pattern TEXT,
  topic TEXT,
  length_bucket TEXT,                 -- short|medium|long
  cta_type TEXT,
  posted_day TEXT,
  posted_hour INTEGER,
  engagement_score REAL,
  captured_week TEXT NOT NULL,        -- ISO week, e.g. 2026-W42
  created_at TEXT NOT NULL,
  UNIQUE(external_media_id, captured_week)
);

CREATE TABLE IF NOT EXISTS insights (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  post_id INTEGER NOT NULL REFERENCES posts(id),
  checkpoint TEXT NOT NULL,           -- 1h|24h|72h|manual
  views INTEGER, reach INTEGER, likes INTEGER, comments INTEGER,
  shares INTEGER, saves INTEGER, total_interactions INTEGER,
  avg_watch_ms INTEGER,
  raw TEXT,                           -- raw metric dict as JSON (names vary by API)
  fetched_at TEXT NOT NULL,
  UNIQUE(post_id, checkpoint)
);

CREATE TABLE IF NOT EXISTS slots (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  slot_key TEXT NOT NULL,             -- "MON_1930"
  timezone TEXT NOT NULL,
  posts INTEGER NOT NULL DEFAULT 0,
  sum_reach REAL NOT NULL DEFAULT 0,
  sum_shares REAL NOT NULL DEFAULT 0,
  sum_saves REAL NOT NULL DEFAULT 0,
  sum_watch_ms REAL NOT NULL DEFAULT 0,
  updated_at TEXT NOT NULL,
  UNIQUE(slot_key, timezone)
);

CREATE TABLE IF NOT EXISTS comments (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  post_id INTEGER NOT NULL REFERENCES posts(id),
  ig_comment_id TEXT UNIQUE,
  username TEXT NOT NULL,
  text TEXT NOT NULL,
  matched_keyword INTEGER NOT NULL DEFAULT 0,
  dm_sent INTEGER NOT NULL DEFAULT 0,
  opt_out INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS dms (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  comment_id INTEGER UNIQUE REFERENCES comments(id),
  post_id INTEGER NOT NULL,
  username TEXT NOT NULL,
  message_id TEXT,                   -- Graph message id
  status TEXT NOT NULL DEFAULT 'sent',  -- sent|failed|opted_out
  error TEXT,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS events (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  ts TEXT NOT NULL,
  kind TEXT NOT NULL,                -- e.g. publish.attempt, dm.sent, killswitch.on
  detail TEXT,                        -- JSON blob
  ok INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS meta (
  key TEXT PRIMARY KEY,
  value TEXT NOT NULL
);
"""

_expected_tables = {"posts", "scripts", "reference_patterns", "insights", "slots",
                    "comments", "dms", "events", "meta"}

_conn: sqlite3.Connection | None = None
_lock = threading.Lock()


def now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def connect() -> sqlite3.Connection:
    """Single shared connection; check_same_thread=False with external lock."""
    global _conn
    if _conn is None:
        settings.db_path.parent.mkdir(parents=True, exist_ok=True)
        _conn = sqlite3.connect(settings.db_path, check_same_thread=False)
        _conn.row_factory = sqlite3.Row
        _conn.execute("PRAGMA journal_mode=WAL")
        _conn.execute("PRAGMA foreign_keys=ON")
    return _conn


def init_db() -> None:
    """Create tables (idempotent) and record schema version."""
    with _lock:
        conn = connect()
        conn.executescript(SCHEMA_V1)
        conn.execute(
            "INSERT OR IGNORE INTO meta(key, value) VALUES('schema_version','1')")
        conn.commit()
        _assert_tables()


def _assert_tables() -> None:
    found = {r[0] for r in connect().execute(
        "SELECT name FROM sqlite_master WHERE type='table'")}
    missing = _expected_tables - found
    if missing:
        raise RuntimeError(f"missing tables: {missing}")


def log_event(kind: str, detail: dict | None = None, ok: bool = True) -> None:
    """Append-only audit trail. Every outbound action MUST call this."""
    import json
    with _lock:
        conn = connect()
        conn.execute(
            "INSERT INTO events(ts, kind, detail, ok) VALUES (?,?,?,?)",
            (now_iso(), kind, json.dumps(detail or {}), int(ok)))
        conn.commit()


def get_meta(key: str, default: str = "") -> str:
    row = connect().execute(
        "SELECT value FROM meta WHERE key=?", (key,)).fetchone()
    return row["value"] if row else default


def set_meta(key: str, value: str) -> None:
    with _lock:
        conn = connect()
        conn.execute("INSERT INTO meta(key,value) VALUES(?,?) "
                     "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                     (key, value))
        conn.commit()
