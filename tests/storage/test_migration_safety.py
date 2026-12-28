"""Data-safety tests for storage migrations.

The overriding requirement: migrations must NEVER lose user data.
- canonicalization merges duplicates (keeps the richest record) instead of
  blindly deleting,
- the old pattern_progress table, which nothing uses now, is left as it was,
- a backup snapshot is taken before a versioned migration mutates a DB that
  already contains user data.
"""

from datetime import datetime
from pathlib import Path

import pytest
import pytest_asyncio

from dsa_coach.storage.db import Database
from dsa_coach.storage.models import QuestCompletion


@pytest_asyncio.fixture
async def db(tmp_path: Path):
    database = Database(tmp_path / "test.db")
    await database.connect()
    yield database
    await database.close()


async def _add_completion(
    database: Database,
    quest_id: str,
    pattern_id: str,
    *,
    review_count: int = 0,
    completed_at: datetime | None = None,
    last_reviewed: datetime | None = None,
) -> None:
    await database.upsert_quest_completion(
        QuestCompletion(
            id=f"default_{quest_id}",
            user_id="default",
            quest_id=quest_id,
            pattern_id=pattern_id,
            completed_at=completed_at or datetime.now(),
            review_count=review_count,
            last_reviewed=last_reviewed,
        )
    )


@pytest.mark.asyncio
async def test_an_upgrade_keeps_the_old_pattern_table(tmp_path: Path):
    """Nothing uses pattern_progress now, so an upgrade must leave it alone."""
    path = tmp_path / "old.db"
    async with Database(path) as old:
        await _add_completion(old, "graphs_clone_graph", "graphs")
        await old.conn.execute(
            "INSERT INTO pattern_progress (id, pattern_id, progress, quests_total,"
            " mastered) VALUES ('default_graphs', 'graphs', 71, 8, 1)"
        )
        await old.conn.commit()
        await old._set_schema_version(6)

    async with Database(path) as db:
        async with db.conn.execute(
            "SELECT progress, quests_total, mastered FROM pattern_progress"
        ) as cursor:
            assert [tuple(r) for r in await cursor.fetchall()] == [(71, 8, 1)]
        assert await db.get_total_quests_completed("default") == 1


@pytest.mark.asyncio
async def test_canonicalize_merges_duplicate_without_losing_data(db: Database):
    """An alias + canonical duplicate merges into one richest record."""
    await _add_completion(
        db,
        "course_schedule",  # alias
        "graphs",
        review_count=5,
        completed_at=datetime(2026, 1, 1),
    )
    await _add_completion(
        db,
        "graphs_course_schedule",  # canonical
        "graphs",
        review_count=1,
        completed_at=datetime(2026, 2, 1),
    )
    await _add_completion(
        db, "arrays_hashing_two_sum", "arrays_hashing", review_count=2
    )

    await db._migrate_canonicalize_quest_ids()

    # Alias gone, canonical remains.
    assert await db.get_quest_completion("default", "course_schedule") is None
    merged = await db.get_quest_completion("default", "graphs_course_schedule")
    assert merged is not None
    # Richest data preserved (max reviews, earliest completion).
    assert merged.review_count == 5
    assert merged.completed_at == datetime(2026, 1, 1)

    # Unrelated record untouched.
    assert (
        await db.get_quest_completion("default", "arrays_hashing_two_sum") is not None
    )


@pytest.mark.asyncio
async def test_backup_created_before_versioned_migration_with_data(tmp_path: Path):
    """Re-running a versioned migration on a populated DB snapshots a backup."""
    path = tmp_path / "test.db"

    database = Database(path)
    await database.connect()
    await _add_completion(database, "graphs_course_schedule", "graphs")
    # Simulate a pre-migration database.
    await database._set_schema_version(0)
    await database.close()

    reopened = Database(path)
    await reopened.connect()
    try:
        backups = list((path.parent / "backups").glob("*.bak"))
        assert backups, "expected a backup snapshot before migrating populated DB"
        # Data fully intact after migration.
        assert await reopened.get_total_quests_completed("default") == 1
    finally:
        await reopened.close()
