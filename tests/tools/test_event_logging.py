"""Tests that solves and reviews append practice_events."""

from pathlib import Path

import pytest
import pytest_asyncio

from dsa_coach.storage.db import Database
from dsa_coach.tools.progress_review import record_review
from dsa_coach.tools.session_quest import complete_quest, start_quest
from tests.attempt_helpers import prove, queue_session


@pytest_asyncio.fixture
async def test_db(tmp_path: Path):
    db = Database(tmp_path / "test.db")
    await db.connect()
    yield db
    await db.close()


@pytest.mark.asyncio
async def test_complete_quest_logs_solve_event(test_db):
    await start_quest(
        db=test_db,
        quest_id="arrays_hashing_two_sum",
        user_id="u",
    )
    await prove(test_db, user_id="u", shown=True)
    await complete_quest(db=test_db, user_id="u")

    events = await test_db.get_practice_events("u")
    solves = [e for e in events if e.event_type == "solve"]
    assert len(solves) == 1
    assert solves[0].quest_id == "arrays_hashing_two_sum"
    assert solves[0].hints_used == 1


@pytest.mark.asyncio
async def test_record_review_logs_review_event_with_failure(test_db):
    session = await queue_session(test_db)
    await record_review(
        db=test_db,
        quest_id="arrays_hashing_two_sum",
        success=False,
        session_id=session.id,
    )

    events = await test_db.get_practice_events()
    reviews = [e for e in events if e.event_type == "review"]
    assert len(reviews) == 1
    assert reviews[0].success is False
    assert reviews[0].quest_id == "arrays_hashing_two_sum"
