"""Schema v11: the attempts table arrives without touching a single old row."""

import sqlite3
from datetime import datetime
from pathlib import Path

import pytest

from dsa_coach.storage.db import Database
from dsa_coach.storage.models import Attempt, QuestCompletion

QUEST = "arrays_hashing_two_sum"
NEW_COLUMNS = {"practice_events": {"credit", "attempt_id"}}
NOW = datetime(2026, 12, 1, 9, 0)


async def make_v10(path: Path) -> None:
    """Fill a database, then take it back to the v10 schema."""
    async with Database(path) as db:
        await db.get_or_create_profile("default")
        await db.upsert_quest_completion(
            QuestCompletion(
                id="", quest_id=QUEST, pattern_id="arrays_hashing", completed_at=NOW
            )
        )
        for kind in ("solve", "review"):
            await db.add_practice_event(
                "default", QUEST, "arrays_hashing", kind, event_date=NOW
            )
        session = await db.create_session(session_type="review")
        await db.update_session_metadata(
            session.id,
            {
                "review_queue": {
                    "current": 0,
                    "items": [
                        {"key": "slot-1", "quest_id": QUEST, "status": "pending"}
                    ],
                }
            },
        )
        await db.add_mistake(
            "default", QUEST, "arrays_hashing", "edge_case", "empty input"
        )
        await db.add_milestone("default", "no_hints", "First solve")
        for statement in (
            "DROP TABLE IF EXISTS attempts",
            "ALTER TABLE practice_events DROP COLUMN credit",
            "ALTER TABLE practice_events DROP COLUMN attempt_id",
        ):
            await db.conn.execute(statement)
        await db._set_schema_version(10)


def snapshot(path: Path) -> dict[str, list[tuple]]:
    """Return every row of every v10 table, with v10 columns only."""
    con = sqlite3.connect(path)
    try:
        tables = [
            name
            for (name,) in con.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            )
            if name not in {"attempts", "schema_version"}
            and not name.startswith("sqlite_")
        ]
        rows = {}
        for table in sorted(tables):
            columns = [
                row[1]
                for row in con.execute(f"PRAGMA table_info({table})")
                if row[1] not in NEW_COLUMNS.get(table, set())
            ]
            rows[table] = sorted(
                con.execute(f"SELECT {','.join(columns)} FROM {table}").fetchall(),
                key=repr,
            )
        return rows
    finally:
        con.close()


def schema_state(path: Path) -> tuple[int, bool, bool]:
    """Return (version, attempts exists, credit column exists)."""
    con = sqlite3.connect(path)
    try:
        [(version,)] = con.execute("SELECT MAX(version) FROM schema_version")
        table = con.execute(
            "SELECT 1 FROM sqlite_master WHERE name='attempts'"
        ).fetchone()
        columns = [r[1] for r in con.execute("PRAGMA table_info(practice_events)")]
        return version, table is not None, "credit" in columns
    finally:
        con.close()


def practice(attempt_id: str, **changes) -> Attempt:
    fields = {
        "id": attempt_id,
        "quest_id": QUEST,
        "source": "fast_track",
        "kind": "practice",
        "started_at": NOW,
    }
    return Attempt(**{**fields, **changes})


async def test_v11_keeps_every_old_row(tmp_path):
    path = tmp_path / "coach.db"
    await make_v10(path)
    before = snapshot(path)
    assert schema_state(path) == (10, False, False)
    assert all(before[t] for t in ("practice_events", "mistakes", "milestones"))

    async with Database(path) as db:
        assert await db._get_schema_version() == 11
        assert await db.get_attempts("default") == []
        assert {e.credit for e in await db.get_practice_events()} == {None}

    assert snapshot(path) == before
    [backup] = (tmp_path / "backups").glob("coach.db.v11_premigrate.*.bak")
    assert snapshot(backup) == before


async def test_v11_second_start_changes_nothing(tmp_path):
    path = tmp_path / "coach.db"
    await make_v10(path)
    before = snapshot(path)
    for _ in range(2):
        async with Database(path):
            pass
    assert snapshot(path) == before
    assert len(list((tmp_path / "backups").glob("*.v11_premigrate.*.bak"))) == 1


async def test_failed_backup_stops_the_migration(tmp_path, monkeypatch):
    path = tmp_path / "coach.db"
    await make_v10(path)

    async def no_space(self, tag):
        raise OSError("disk full")

    monkeypatch.setattr(Database, "_backup_database", no_space)
    db = Database(path)
    with pytest.raises(OSError, match="disk full"):
        await db.connect()
    await db.close()
    assert schema_state(path) == (10, False, False)


async def test_failed_migration_rolls_back_and_can_run_again(tmp_path, monkeypatch):
    path = tmp_path / "coach.db"
    await make_v10(path)
    before = snapshot(path)
    original = Database._migrate_v11_attempts

    async def stops_late(self):
        await original(self)
        raise RuntimeError("power loss")

    with monkeypatch.context() as patch:
        patch.setattr(Database, "_migrate_v11_attempts", stops_late)
        db = Database(path)
        with pytest.raises(RuntimeError, match="power loss"):
            await db.connect()
        await db.close()
    assert schema_state(path) == (10, False, False)
    assert snapshot(path) == before

    async with Database(path):
        pass
    assert schema_state(path) == (11, True, True)
    assert snapshot(path) == before


async def test_one_open_practice_attempt_per_problem(tmp_path):
    async with Database(tmp_path / "coach.db") as db:
        await db.insert_attempt(practice("a1"))
        with pytest.raises(sqlite3.IntegrityError):
            await db.insert_attempt(practice("a2"))
        await db.insert_attempt(practice("a3", status="finished", finished_at=NOW))
        await db.insert_attempt(practice("a4", kind="review"))
        open_attempt = await db.get_open_practice("default", QUEST)
        assert open_attempt is not None and open_attempt.id == "a1"


async def test_attempt_round_trip(tmp_path):
    saved = practice(
        "a1",
        session_id="s1",
        solutions_shown=[{"kind": "code", "at": NOW.isoformat(), "digest": "d"}],
        explanation={
            "why": {"message_id": "m", "at": NOW.isoformat(), "independent": True}
        },
        passed_at=NOW,
        passed_independent=True,
        draft_code="def f(): ...",
        was_blind=True,
    )
    async with Database(tmp_path / "coach.db") as db:
        await db.insert_attempt(practice("a1"))
        await db.update_attempt(saved)
        assert await db.get_attempt("a1") == saved
        assert await db.get_attempt("missing") is None
        assert await db.get_attempts("default", QUEST) == [saved]
        assert await db.get_attempts("someone-else") == []


async def test_event_keeps_its_credit(tmp_path):
    async with Database(tmp_path / "coach.db") as db:
        await db.add_practice_event(
            "default",
            QUEST,
            "arrays_hashing",
            "solve",
            credit="coded",
            attempt_id="a1",
        )
        [event] = await db.get_practice_events()
        assert (event.credit, event.attempt_id) == ("coded", "a1")
