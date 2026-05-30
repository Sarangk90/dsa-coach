"""Tests for practice_events CRUD and backfill."""

import tempfile
from datetime import datetime
from pathlib import Path

import pytest
import pytest_asyncio

from dsa_coach.storage.db import Database
from dsa_coach.storage.models import QuestCompletion


@pytest_asyncio.fixture
async def test_db():
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        db_path = Path(f.name)
    db = Database(db_path)
    await db.connect()
    yield db
    await db.close()
    db_path.unlink(missing_ok=True)


@pytest.mark.asyncio
async def test_add_and_get_practice_event(test_db):
    await test_db.add_practice_event(
        user_id="u",
        quest_id="q1",
        pattern_id="p1",
        event_type="solve",
        success=True,
        time_minutes=20,
        hints_used=1,
    )
    events = await test_db.get_practice_events("u")
    assert len(events) == 1
    assert events[0].event_type == "solve"
    assert events[0].quest_id == "q1"
    assert events[0].time_minutes == 20
    assert events[0].success is True


@pytest.mark.asyncio
async def test_get_practice_events_ordered_by_date(test_db):
    await test_db.add_practice_event(
        user_id="u",
        quest_id="q1",
        pattern_id="p1",
        event_type="review",
        success=False,
        event_date=datetime(2026, 5, 10, 9, 0),
    )
    await test_db.add_practice_event(
        user_id="u",
        quest_id="q1",
        pattern_id="p1",
        event_type="solve",
        success=True,
        event_date=datetime(2026, 5, 1, 9, 0),
    )
    events = await test_db.get_practice_events("u")
    assert [e.event_type for e in events] == ["solve", "review"]


@pytest.mark.asyncio
async def test_seed_backfills_solve_and_latest_review(test_db):
    # q1: solved, never reviewed -> one solve event
    await test_db.upsert_quest_completion(
        QuestCompletion(
            id="default_q1",
            user_id="default",
            quest_id="q1",
            pattern_id="p",
            completed_at=datetime(2026, 5, 1, 10, 0),
            success=True,
        )
    )
    # q2: solved + reviewed twice -> solve event + one review event
    await test_db.upsert_quest_completion(
        QuestCompletion(
            id="default_q2",
            user_id="default",
            quest_id="q2",
            pattern_id="p",
            completed_at=datetime(2026, 5, 1, 10, 0),
            review_count=2,
            last_reviewed=datetime(2026, 5, 8, 10, 0),
        )
    )

    await test_db._migrate_seed_practice_events()

    events = await test_db.get_practice_events("default")
    types = sorted(e.event_type for e in events)
    assert types == ["review", "solve", "solve"]


@pytest.mark.asyncio
async def test_seed_is_idempotent(test_db):
    await test_db.upsert_quest_completion(
        QuestCompletion(
            id="default_q1",
            user_id="default",
            quest_id="q1",
            pattern_id="p",
            completed_at=datetime(2026, 5, 1, 10, 0),
            success=True,
        )
    )
    await test_db._migrate_seed_practice_events()
    first = await test_db.get_practice_events("default")
    await test_db._migrate_seed_practice_events()
    second = await test_db.get_practice_events("default")
    assert len(first) == len(second) == 1
