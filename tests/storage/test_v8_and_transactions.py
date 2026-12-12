"""TDD tests for Schema v8, WAL mode, targeted session updates, and atomic transactions."""

from __future__ import annotations

import asyncio
from pathlib import Path

import aiosqlite
import pytest

from dsa_coach.services.progress_recorder import record_review_result, record_solve
from dsa_coach.storage.db import SCHEMA_VERSION, Database


@pytest.mark.asyncio
async def test_wal_and_pragmas_enabled_on_file_db(tmp_path: Path):
    """File-backed databases enable WAL mode, busy_timeout, and foreign keys."""
    db_path = tmp_path / "test_wal.db"
    async with Database(db_path) as db:
        async with db.conn.execute("PRAGMA journal_mode") as cur:
            row = await cur.fetchone()
            assert row is not None
            assert str(row[0]).lower() == "wal"

        async with db.conn.execute("PRAGMA busy_timeout") as cur:
            row = await cur.fetchone()
            assert row is not None
            assert int(row[0]) >= 5000

        async with db.conn.execute("PRAGMA foreign_keys") as cur:
            row = await cur.fetchone()
            assert row is not None
            assert int(row[0]) == 1


@pytest.mark.asyncio
async def test_v8_migration_from_v7_session_only_db_creates_backup_and_skips_v7_work(
    tmp_path: Path, monkeypatch
):
    """Upgrading a v7 session-only DB to v8 creates a backup, adds v8 schema,
    and does not re-run v6/v7 canonicalize/resync migrations."""
    db_path = tmp_path / "legacy_v7.db"

    # Build a minimal v7 DB with only a session + message + legacy practice_event.
    async with aiosqlite.connect(db_path) as raw:
        await raw.executescript(
            """
            CREATE TABLE sessions (
                id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL DEFAULT 'default',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                current_pattern TEXT,
                current_quest TEXT,
                session_type TEXT NOT NULL DEFAULT 'general',
                metadata TEXT NOT NULL DEFAULT '{}'
            );
            CREATE TABLE messages (
                id TEXT PRIMARY KEY,
                session_id TEXT NOT NULL,
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                thinking TEXT,
                thinking_signature TEXT,
                tool_name TEXT,
                tool_args TEXT,
                created_at TEXT NOT NULL
            );
            CREATE TABLE practice_events (
                id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL DEFAULT 'default',
                quest_id TEXT NOT NULL,
                pattern_id TEXT NOT NULL,
                event_type TEXT NOT NULL,
                event_date TEXT NOT NULL,
                success INTEGER NOT NULL DEFAULT 1,
                time_minutes INTEGER,
                hints_used INTEGER NOT NULL DEFAULT 0
            );
            CREATE TABLE schema_version (version INTEGER PRIMARY KEY);
            INSERT INTO schema_version (version) VALUES (7);
            INSERT INTO sessions (id, user_id, created_at, updated_at, session_type, metadata)
            VALUES ('s1', 'default', '2026-01-01T10:00:00', '2026-01-01T10:00:00', 'general', '{}');
            INSERT INTO practice_events (id, user_id, quest_id, pattern_id, event_type, event_date, success, hints_used)
            VALUES ('pe1', 'default', 'sliding_window_minimum_window_substring', 'sliding_window', 'solve', '2026-01-01T10:00:00', 1, 0);
            """
        )
        await raw.commit()

    called_v7 = False

    async def _fail_if_v7_reruns(self):
        nonlocal called_v7
        called_v7 = True

    monkeypatch.setattr(Database, "_migrate_canonicalize_quest_ids", _fail_if_v7_reruns)

    assert SCHEMA_VERSION >= 8
    async with Database(db_path) as db:
        assert not called_v7, "v6/v7 migration must not re-run when upgrading v7 -> v8"

        # Backup should have been created even for a session-only DB.
        backups = list(
            (tmp_path / "backups").glob(
                f"legacy_v7.db.v{SCHEMA_VERSION}_premigrate.*.bak"
            )
        )
        assert len(backups) == 1

        # New columns and table must exist.
        async with db.conn.execute("PRAGMA table_info(practice_events)") as cur:
            pe_cols = {r["name"] async for r in cur}
        assert "assistance_tracked" in pe_cols

        async with db.conn.execute("PRAGMA table_info(messages)") as cur:
            msg_cols = {r["name"] async for r in cur}
        assert {"turn_id", "tool_use_id"} <= msg_cols

        # Legacy practice_event keeps assistance_tracked = 0.
        events = await db.get_practice_events("default")
        assert len(events) == 1
        assert events[0].assistance_tracked is False

        # pattern_takeaways CRUD works.
        saved = await db.add_pattern_takeaway(
            user_id="default",
            pattern_id="sliding_window",
            takeaway="Shrink while the window remains valid.",
            pitfall="Forgetting to decrement formed count before moving left.",
            session_id="s1",
        )
        items = await db.get_pattern_takeaways("default", "sliding_window")
        assert len(items) == 1
        assert items[0].id == saved.id
        assert items[0].takeaway == "Shrink while the window remains valid."


@pytest.mark.asyncio
async def test_targeted_session_updates_do_not_clobber_focus_columns(tmp_path: Path):
    """update_session_metadata must never overwrite current_quest / current_pattern."""
    async with Database(tmp_path / "sessions.db") as db:
        session = await db.create_session(user_id="default")

        # Simulate start_quest updating focus columns directly in DB.
        await db.update_session_focus(
            session.id,
            current_pattern="sliding_window",
            current_quest="sliding_window_minimum_window_substring",
            session_type="practice",
        )

        # Now update metadata only (like workflow persistence) without having refreshed `session`.
        updated = await db.update_session_metadata(
            session.id, {"mode": "practicing", "blind_mode": True}
        )
        assert updated is not None
        assert updated.current_pattern == "sliding_window"
        assert updated.current_quest == "sliding_window_minimum_window_substring"
        assert updated.session_type == "practice"
        assert updated.metadata["mode"] == "practicing"
        assert updated.metadata["blind_mode"] is True

        # Subsequent metadata patch merges rather than replacing existing keys.
        updated2 = await db.update_session_metadata(
            session.id, {"active_curriculum_mode": "fast_track"}
        )
        assert updated2 is not None
        assert updated2.metadata["blind_mode"] is True
        assert updated2.metadata["active_curriculum_mode"] == "fast_track"


@pytest.mark.asyncio
async def test_transaction_rolls_back_all_writes_on_error(tmp_path: Path):
    """If an exception occurs inside db.transaction(), no partial writes persist."""
    async with Database(tmp_path / "tx.db") as db:
        with pytest.raises(RuntimeError, match="boom"):
            async with db.transaction():
                await db.add_practice_event(
                    user_id="default",
                    quest_id="sliding_window_minimum_window_substring",
                    pattern_id="sliding_window",
                    event_type="solve",
                    assistance_tracked=True,
                )
                raise RuntimeError("boom")

        events = await db.get_practice_events("default")
        assert events == []


@pytest.mark.asyncio
async def test_concurrent_record_solve_and_review_are_atomic(tmp_path: Path):
    """Concurrent record_solve calls on the same quest produce exactly 1 completion
    and 1 tracked practice event; concurrent reviews increment review_count cleanly."""
    async with Database(tmp_path / "concurrent.db") as db:
        quest_id = "sliding_window_minimum_window_substring"

        outcomes = await asyncio.gather(
            record_solve(db, "default", quest_id, hints_used=0),
            record_solve(db, "default", quest_id, hints_used=0),
        )
        assert all(o is not None for o in outcomes)
        already_flags = sorted(bool(o.already_completed) for o in outcomes if o)
        assert already_flags == [False, True]

        events = await db.get_practice_events("default")
        assert len(events) == 1
        assert events[0].assistance_tracked is True

        review_outcomes = await asyncio.gather(
            record_review_result(db, "default", quest_id, success=True, hints_used=0),
            record_review_result(db, "default", quest_id, success=True, hints_used=0),
        )
        counts = sorted(r.review_count for r in review_outcomes if r)
        assert counts == [1, 2]
