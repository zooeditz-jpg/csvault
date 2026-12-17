"""Phase 0 tests: DB schema, kill switch, event log, config, llm adapter."""
from __future__ import annotations

import sqlite3

import pytest

from app.core import db, kill


@pytest.fixture(scope="module", autouse=True)
def _db(tmp_path_factory):
    """Point settings at a throwaway DB before any db call."""
    from app.core.config import ROOT
    tmp = tmp_path_factory.mktemp("db")
    db._conn = None  # reset any earlier connection
    old = db.settings.db_path
    # monkeypatch db_path
    import app.core.config as cfg
    cfg.settings.app.database = str(tmp / "test.db")
    db.settings.db_path.parent  # ensure property reevaluates
    db.settings.db_path  # property reads ROOT / app.database
    db.init_db()
    yield
    db._conn = None
    cfg.settings.app.database = old


EXPECTED_TABLES = {"posts", "scripts", "reference_patterns", "insights", "slots",
                   "comments", "dms", "events", "meta"}


def test_all_tables_created():
    found = {r[0] for r in db.connect().execute(
        "SELECT name FROM sqlite_master WHERE type='table'")}
    assert EXPECTED_TABLES <= found


def test_killswitch_roundtrip():
    assert not kill.is_halted()
    kill.halt("test")
    assert kill.is_halted()
    with pytest.raises(RuntimeError):
        kill.guard("job_x")
    kill.resume()
    assert not kill.is_halted()


def test_killswitch_durable_in_meta():
    kill.halt("meta test")
    assert db.get_meta("killswitch") == "on"
    kill.resume()
    assert db.get_meta("killswitch") == "off"


def test_event_log_append():
    before = db.connect().execute("SELECT COUNT(*) c FROM events").fetchone()["c"]
    db.log_event("unit.test", {"x": 1})
    after = db.connect().execute("SELECT COUNT(*) c FROM events").fetchone()["c"]
    assert after == before + 1


def test_events_row_shape():
    row = db.connect().execute(
        "SELECT ts, kind, detail, ok FROM events ORDER BY id DESC LIMIT 1").fetchone()
    assert row["kind"] == "unit.test"
    assert row["ok"] == 1


def test_posts_unique_media_id():
    cur = db.connect().execute(
        "INSERT INTO posts(title, pillar, created_at, updated_at) "
        "VALUES('t','claude_tips',?,?)", (db.now_iso(), db.now_iso()))
    post_id = cur.lastrowid
    try:
        db.connect().execute(
            "INSERT INTO posts(title, pillar, ig_media_id, created_at, updated_at) "
            "VALUES('t2','skill_demo','dup',?,?)", (db.now_iso(), db.now_iso()))
        db.connect().commit()
        with pytest.raises(sqlite3.IntegrityError):
            db.connect().execute(
                "INSERT INTO posts(title, pillar, ig_media_id, created_at, updated_at) "
                "VALUES('t3','skill_demo','dup',?,?)", (db.now_iso(), db.now_iso()))
        db.connect().rollback()
    finally:
        db.connect().execute("DELETE FROM posts WHERE id=?", (post_id,))
        db.connect().commit()


def test_llm_adapter_dummy():
    from app.core import llm
    from app.core.config import settings
    settings.llm.provider = "dummy"
    out = llm.chat([llm.LLMMessage(role="user", content="hi")])
    assert isinstance(out, str) and out
    settings.llm.provider = "zai"  # restore


def test_llm_json_fence_stripping():
    """chat_json must accept fenced markdown JSON. Use dummy + monkeypatch chat."""
    from app.core import llm
    import json as _json
    orig = llm.chat

    def fake_chat(msgs, temperature=None):
        return "```json\n{\"a\": 1}\n```"

    llm.chat = fake_chat
    try:
        assert llm.chat_json([]) == {"a": 1}
    finally:
        llm.chat = orig


def test_scheduler_guards_on_killswitch():
    from app import scheduler
    kill.halt("for scheduler test")
    try:
        with pytest.raises(RuntimeError):
            scheduler.refresh_instagram_token()
    finally:
        kill.resume()
