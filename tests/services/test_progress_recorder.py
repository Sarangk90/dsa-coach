"""The shared recorder: which tables one result changes."""

import asyncio
from datetime import date, timedelta

import pytest

from dsa_coach.services.attempts import finish_attempt, record_self_report
from dsa_coach.storage.db import Database
from tests.attempt_helpers import TWO_SUM, prove, queue_session

USER = "default"


@pytest.fixture
async def test_db(tmp_path):
    async with Database(tmp_path / "test.db") as db:
        yield db


async def test_first_solve_writes_every_table(test_db):
    attempt = await prove(test_db)
    await finish_attempt(test_db, USER, attempt.id, "progressed")

    completion = await test_db.get_quest_completion(USER, TWO_SUM)
    assert (completion.pattern_id, completion.next_review_in) == ("arrays_hashing", 1)
    [event] = await test_db.get_practice_events(USER)
    assert (event.event_type, event.quest_id) == ("solve", TWO_SUM)
    progress = await test_db.get_pattern_progress(USER, "arrays_hashing")
    assert progress.quests_completed == 1
    daily = await test_db.get_derived_daily_stats(USER, date.today().isoformat())
    assert daily["problems_solved"] == 1
    assert await test_db.get_total_quests_completed(USER) == 1


async def test_a_second_solve_is_one_solved_problem(test_db):
    for _ in range(2):
        attempt = await prove(test_db)
        await finish_attempt(test_db, USER, attempt.id, "progressed")
    assert len(await test_db.get_completed_quests(USER, "arrays_hashing")) == 1
    events = await test_db.get_practice_events(USER)
    assert sorted(e.event_type for e in events) == ["review", "solve"]
    daily = await test_db.get_derived_daily_stats(USER, date.today().isoformat())
    assert daily["problems_solved"] == 1


@pytest.mark.parametrize("outcome", ["progressed", "missed"])
async def test_explicit_days_win_over_the_cadence(test_db, outcome):
    session = await queue_session(test_db)
    attempt = await prove(test_db, session_id=session.id)
    result = await finish_attempt(
        test_db, USER, attempt.id, outcome, next_review_in_days=14
    )
    assert result.next_review_date == (date.today() + timedelta(days=14)).isoformat()


async def test_concurrent_writes_are_atomic(test_db):
    attempt = await prove(test_db)
    results = await asyncio.gather(
        *(finish_attempt(test_db, USER, attempt.id, "progressed") for _ in range(3))
    )
    assert results[0] == results[1] == results[2]
    assert len(await test_db.get_practice_events(USER)) == 1

    quest = "sliding_window_minimum_window_substring"
    await asyncio.gather(*(record_self_report(test_db, USER, quest) for _ in range(2)))
    events = [e for e in await test_db.get_practice_events(USER) if e.quest_id == quest]
    assert sorted(e.event_type for e in events) == ["review", "solve"]
    assert await test_db.get_total_quests_completed(USER) == 2
