"""Tests for the shared progress-recording service.

These exercise `record_solve` / `record_review_result` directly against a real
(temp) `Database`, independent of any agent session state or the dashboard.
Both `complete_quest`/`record_review` (agent tools) and `mark_solved`/
`mark_reviewed` (dashboard actions) delegate to this module, so its behavior
*is* the contract both callers must honor.
"""

from datetime import date, timedelta
from pathlib import Path

import pytest
import pytest_asyncio

from dsa_coach.services.progress_recorder import record_review_result, record_solve
from dsa_coach.storage.db import Database


@pytest_asyncio.fixture
async def test_db(tmp_path: Path):
    """Create a fresh test database."""
    db = Database(tmp_path / "test.db")
    await db.connect()
    yield db
    await db.close()


@pytest.mark.asyncio
async def test_record_solve_writes_all_four_tables(test_db: Database):
    """A first-time solve inserts a completion, a practice event, refreshes
    pattern_progress, and bumps today's daily log."""
    user_id = "test_user"
    quest_id = "arrays_hashing_two_sum"

    outcome = await record_solve(
        test_db, user_id, quest_id, time_minutes=25, hints_used=0
    )

    assert outcome is not None
    assert outcome.quest_id == quest_id
    assert outcome.pattern_id == "arrays_hashing"
    assert outcome.already_completed is False
    assert outcome.total_quests_completed == 1

    completion = await test_db.get_quest_completion(user_id, quest_id)
    assert completion is not None
    assert completion.time_minutes == 25
    assert completion.next_review_in == 1

    events = await test_db.get_practice_events(user_id)
    assert len(events) == 1
    assert events[0].event_type == "solve"
    assert events[0].quest_id == quest_id

    pattern_progress = await test_db.get_pattern_progress(user_id, "arrays_hashing")
    assert pattern_progress is not None
    assert pattern_progress.quests_completed == 1
    assert pattern_progress.progress == outcome.pattern_progress

    daily = await test_db.get_derived_daily_stats(user_id, date.today().isoformat())
    assert daily["problems_solved"] == 1


@pytest.mark.asyncio
async def test_record_solve_unknown_quest_returns_none(test_db: Database):
    """An id that doesn't resolve to any curriculum problem is a no-op."""
    outcome = await record_solve(test_db, "test_user", "not_a_real_quest_id")
    assert outcome is None


@pytest.mark.asyncio
async def test_record_solve_twice_is_idempotent(test_db: Database):
    """Re-solving an already-completed quest reports already_completed and
    leaves every derived counter untouched (mirrors complete_quest's guard)."""
    user_id = "test_user"
    quest_id = "arrays_hashing_two_sum"

    first = await record_solve(test_db, user_id, quest_id, time_minutes=30)
    assert first is not None
    assert first.already_completed is False

    pattern_before = await test_db.get_pattern_progress(user_id, "arrays_hashing")

    second = await record_solve(test_db, user_id, quest_id, time_minutes=99)
    assert second is not None
    assert second.already_completed is True

    pattern_after = await test_db.get_pattern_progress(user_id, "arrays_hashing")
    assert pattern_after.quests_completed == pattern_before.quests_completed
    assert pattern_after.progress == pattern_before.progress

    completions = await test_db.get_completed_quests(user_id, "arrays_hashing")
    matching = [c for c in completions if c.quest_id == quest_id]
    assert len(matching) == 1
    # The original record (30 min) is untouched by the rejected re-solve (99 min).
    assert matching[0].time_minutes == 30

    events = await test_db.get_practice_events(user_id)
    assert len(events) == 1  # no second practice event was appended


@pytest.mark.asyncio
async def test_record_solve_awards_mastery_milestone(test_db: Database):
    """Crossing MASTERY_THRESHOLD (80%) on the solve that does it awards a
    pattern_mastered milestone exactly once."""
    user_id = "test_user"
    # arrays_hashing has 6 quests; 5 clean solves = 75/90 = 83.3% (>= 80%).
    quests = [
        "arrays_hashing_two_sum",
        "arrays_hashing_group_anagrams",
        "arrays_hashing_top_k_frequent_elements",
        "arrays_hashing_subarray_sum_equals_k",
        "arrays_hashing_product_of_array_except_self",
    ]

    outcomes = []
    for quest_id in quests:
        outcomes.append(await record_solve(test_db, user_id, quest_id))

    assert all(o.milestone_awarded is None for o in outcomes[:-1])
    last = outcomes[-1]
    assert last.pattern_progress >= 80
    assert last.milestone_awarded is not None
    assert last.milestone_awarded["type"] == "pattern_mastered"

    pattern_progress = await test_db.get_pattern_progress(user_id, "arrays_hashing")
    assert pattern_progress.mastered is True

    milestones = await test_db.get_recent_milestones(user_id, days=1)
    mastery_milestones = [m for m in milestones if m["type"] == "pattern_mastered"]
    assert len(mastery_milestones) == 1


@pytest.mark.asyncio
async def test_record_review_result_unknown_quest_returns_none(test_db: Database):
    """A quest with no completion record has nothing to review."""
    outcome = await record_review_result(test_db, "test_user", "arrays_hashing_two_sum")
    assert outcome is None


@pytest.mark.asyncio
async def test_record_review_result_increments_and_logs_event(test_db: Database):
    """A review bumps review_count, appends a review practice event, and
    schedules the next review via the normal cadence."""
    user_id = "test_user"
    quest_id = "arrays_hashing_two_sum"
    await record_solve(test_db, user_id, quest_id)

    outcome = await record_review_result(test_db, user_id, quest_id, success=True)

    assert outcome is not None
    assert outcome.quest_id == quest_id
    assert outcome.review_count == 1
    assert outcome.next_review_in_days > 0

    completion = await test_db.get_quest_completion(user_id, quest_id)
    assert completion.review_count == 1

    events = await test_db.get_practice_events(user_id)
    review_events = [e for e in events if e.event_type == "review"]
    assert len(review_events) == 1
    assert review_events[0].success is True


@pytest.mark.asyncio
async def test_record_review_result_explicit_days_overrides_cadence(
    test_db: Database,
):
    """An explicit next_review_in_days wins over the automatic cadence, even
    on a failed review (which would otherwise force a 1-day interval)."""
    user_id = "test_user"
    quest_id = "arrays_hashing_two_sum"
    await record_solve(test_db, user_id, quest_id)

    outcome = await record_review_result(
        test_db, user_id, quest_id, success=False, next_review_in_days=14
    )

    assert outcome is not None
    assert outcome.next_review_in_days == 14
    expected_date = (date.today() + timedelta(days=14)).isoformat()
    assert outcome.next_review_date == expected_date


@pytest.mark.asyncio
async def test_record_review_result_does_not_award_milestone(test_db: Database):
    """Unlike solves, reviews flip the mastered flag but never award a
    milestone (existing asymmetry, preserved intentionally)."""
    user_id = "test_user"
    quests = [
        "arrays_hashing_two_sum",
        "arrays_hashing_group_anagrams",
        "arrays_hashing_top_k_frequent_elements",
        "arrays_hashing_subarray_sum_equals_k",
    ]
    for quest_id in quests:
        await record_solve(test_db, user_id, quest_id, hints_used=2)  # +10 each = 40/90

    # A clean review redeems the last quest to full credit, pushing progress up.
    outcome = await record_review_result(
        test_db, user_id, quests[-1], success=True, hints_used=0
    )
    assert outcome is not None

    milestones = await test_db.get_recent_milestones(user_id, days=1)
    assert not any(m["type"] == "pattern_mastered" for m in milestones)
