"""Tests for complete_quest idempotency.

These tests ensure that completing the same quest multiple times
does not inflate progress counters or progress scores.
"""

from pathlib import Path

import pytest
import pytest_asyncio

from dsa_coach.services.dashboard_service import get_pattern_standings
from dsa_coach.storage.db import Database
from dsa_coach.tools.session_quest import complete_quest, start_quest
from tests.attempt_helpers import prove


@pytest_asyncio.fixture
async def test_db(tmp_path: Path):
    """Create a fresh test database."""
    db = Database(tmp_path / "test.db")
    await db.connect()
    yield db
    await db.close()


@pytest.mark.asyncio
async def test_complete_quest_only_counts_once(test_db: Database):
    """Completing the same quest twice should only increment counters once."""
    user_id = "test_user"

    # Start a quest
    start_result = await start_quest(
        db=test_db,
        quest_id="arrays_hashing_two_sum",
        user_id=user_id,
    )
    assert start_result.success

    # Complete it first time
    await prove(test_db, "arrays_hashing_two_sum", user_id=user_id)
    first_complete = await complete_quest(db=test_db, user_id=user_id)
    assert first_complete.success
    assert first_complete.data["credit"] == "coded"
    assert "note_suggestion" not in first_complete.data  # the notes feature is gone

    # Get the counts after first completion
    profile_after_first = await test_db.get_or_create_profile(user_id)
    standings_after_first = await get_pattern_standings(test_db, user_id)

    first_quests_completed = profile_after_first.quests_completed
    assert standings_after_first["arrays_hashing"].solved == 1

    # Start the same quest again
    await start_quest(
        db=test_db,
        quest_id="arrays_hashing_two_sum",
        user_id=user_id,
    )

    # Complete it a SECOND time
    await prove(test_db, "arrays_hashing_two_sum", user_id=user_id)
    second_complete = await complete_quest(db=test_db, user_id=user_id)

    # A second pass is real practice, but it is not a second solved problem.
    assert second_complete.data["status"] == "recorded"
    completion = await test_db.get_quest_completion(user_id, "arrays_hashing_two_sum")
    assert completion.review_count == 0

    # Verify counters DID NOT increment
    profile_after_second = await test_db.get_or_create_profile(user_id)

    assert profile_after_second.quests_completed == first_quests_completed, (
        f"Profile quests_completed increased from {first_quests_completed} "
        f"to {profile_after_second.quests_completed} on re-completion!"
    )

    assert await get_pattern_standings(test_db, user_id) == standings_after_first


@pytest.mark.asyncio
async def test_complete_quest_requires_active_quest(test_db: Database):
    """Completing without an active quest should fail gracefully."""
    user_id = "test_user"

    # Try to complete without starting a quest
    result = await complete_quest(db=test_db, user_id=user_id)

    assert result.success is False
    assert "No quest currently assigned" in result.error


@pytest.mark.asyncio
async def test_quest_completion_records_are_unique(test_db: Database):
    """Only one completion record should exist per quest."""
    user_id = "test_user"

    # Complete the same quest 3 times
    for _ in range(3):
        await start_quest(
            db=test_db,
            quest_id="arrays_hashing_two_sum",
            user_id=user_id,
        )
        await prove(test_db, "arrays_hashing_two_sum", user_id=user_id)
        await complete_quest(db=test_db, user_id=user_id)

    # There should only be ONE completion record
    completions = await test_db.get_completed_quests(user_id, "arrays_hashing")
    two_sum_completions = [
        c for c in completions if c.quest_id == "arrays_hashing_two_sum"
    ]

    assert len(two_sum_completions) == 1, (
        f"Expected 1 completion record, found {len(two_sum_completions)}"
    )


@pytest.mark.asyncio
async def test_total_quests_completed_matches_records(test_db: Database):
    """Total quests completed should match actual completion records."""
    user_id = "test_user"

    # Complete quests across different patterns
    quests = [
        "arrays_hashing_two_sum",
        "sliding_window_longest_substring",
        "two_pointers_3sum",
    ]

    for quest_id in quests:
        await start_quest(
            db=test_db,
            quest_id=quest_id,
            user_id=user_id,
        )
        await prove(test_db, quest_id, user_id=user_id)
        await complete_quest(db=test_db, user_id=user_id)

    # Get actual records (all patterns)
    all_completions = await test_db.get_completed_quests(user_id)
    actual_total = len(all_completions)

    # Get derived total
    derived_total = await test_db.get_total_quests_completed(user_id)

    assert derived_total == actual_total, (
        f"Derived total ({derived_total}) != actual total ({actual_total})"
    )
