"""Tests for redeemable progress.

A completion done with help is worth fewer points initially, but a later clean
review with evidence should redeem it to full points.
"""

from pathlib import Path

import pytest
import pytest_asyncio

from dsa_coach.storage.db import Database
from dsa_coach.tools.consolidated import complete_quest, record_review, start_quest
from tests.attempt_helpers import prove


@pytest_asyncio.fixture
async def test_db(tmp_path: Path):
    db = Database(tmp_path / "test.db")
    await db.connect()
    yield db
    await db.close()


@pytest.mark.asyncio
async def test_clean_review_redeems_hinted_completion(test_db: Database):
    user_id = "test_user"
    pattern_id = "arrays_hashing"

    await start_quest(
        db=test_db,
        quest_id="arrays_hashing_two_sum",
        open_browser=False,
        user_id=user_id,
    )
    await complete_quest(
        db=test_db,
        success=True,
        time_minutes=30,
        hints_used=2,
        user_id=user_id,
    )

    before = await test_db.get_derived_pattern_stats(
        user_id, pattern_id, quests_total=6
    )

    await prove(test_db, user_id=user_id)
    await record_review(
        db=test_db,
        quest_id="arrays_hashing_two_sum",
        success=True,
        user_id=user_id,
    )

    after = await test_db.get_derived_pattern_stats(user_id, pattern_id, quests_total=6)

    assert after["progress"] > before["progress"]


@pytest.mark.asyncio
async def test_review_without_evidence_does_not_redeem(test_db: Database):
    user_id = "test_user"
    pattern_id = "arrays_hashing"

    await start_quest(
        db=test_db,
        quest_id="arrays_hashing_two_sum",
        open_browser=False,
        user_id=user_id,
    )
    await complete_quest(
        db=test_db,
        success=True,
        time_minutes=30,
        hints_used=2,
        user_id=user_id,
    )

    before = await test_db.get_derived_pattern_stats(
        user_id, pattern_id, quests_total=6
    )

    await record_review(
        db=test_db,
        quest_id="arrays_hashing_two_sum",
        success=True,
        user_id=user_id,
    )

    after = await test_db.get_derived_pattern_stats(user_id, pattern_id, quests_total=6)

    assert after["progress"] == before["progress"]
