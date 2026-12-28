"""Tests for redeemable progress.

A solve with help counts for less, but a later clean review with evidence raises
the score of the pattern.
"""

from pathlib import Path

import pytest
import pytest_asyncio

from dsa_coach.services.dashboard_service import get_pattern_standings
from dsa_coach.storage.db import Database
from dsa_coach.tools.progress_review import record_review
from tests.attempt_helpers import prove, solved_with_help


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

    await solved_with_help(test_db, "arrays_hashing_two_sum", user_id)

    before = (await get_pattern_standings(test_db, user_id))[pattern_id]

    await prove(test_db, user_id=user_id)
    await record_review(
        db=test_db,
        quest_id="arrays_hashing_two_sum",
        success=True,
        user_id=user_id,
    )

    after = (await get_pattern_standings(test_db, user_id))[pattern_id]

    assert after.score > before.score


@pytest.mark.asyncio
async def test_review_without_evidence_does_not_redeem(test_db: Database):
    user_id = "test_user"
    pattern_id = "arrays_hashing"

    await solved_with_help(test_db, "arrays_hashing_two_sum", user_id)

    before = (await get_pattern_standings(test_db, user_id))[pattern_id]

    await record_review(
        db=test_db,
        quest_id="arrays_hashing_two_sum",
        success=True,
        user_id=user_id,
    )

    after = (await get_pattern_standings(test_db, user_id))[pattern_id]

    assert (after.score, after.coded) == (before.score, before.coded)
