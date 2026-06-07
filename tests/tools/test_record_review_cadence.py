"""record_review should use the interview-aware cadence when an interview date is set."""

from datetime import datetime, timedelta
from pathlib import Path

import pytest
import pytest_asyncio

from dsa_coach.storage.db import Database
from dsa_coach.storage.models import QuestCompletion
from dsa_coach.tools.consolidated import record_review


@pytest_asyncio.fixture
async def test_db(tmp_path: Path):
    db = Database(tmp_path / "test.db")
    await db.connect()
    yield db
    await db.close()


async def _seed(db: Database, user_id: str = "default") -> None:
    await db.upsert_quest_completion(
        QuestCompletion(
            id=f"{user_id}_arrays_hashing_two_sum",
            user_id=user_id,
            quest_id="arrays_hashing_two_sum",
            pattern_id="arrays_hashing",
            completed_at=datetime.now(),
            review_count=0,
        )
    )


@pytest.mark.asyncio
async def test_record_review_uses_window_cadence_with_interview_date(test_db: Database):
    await _seed(test_db)
    # Interview ~20 days out -> deadline (interview - 9) ~11 days out -> run-up active.
    interview = (datetime.now().date() + timedelta(days=20)).isoformat()
    await test_db.set_interview_date("default", interview)

    result = await record_review(db=test_db, quest_id="arrays_hashing_two_sum")
    assert result.success
    # First review in run-up -> window interval 2 (not the normal first interval 3).
    assert result.data["next_review_in_days"] == 2


@pytest.mark.asyncio
async def test_record_review_falls_back_to_normal_without_interview_date(
    test_db: Database,
):
    await _seed(test_db)
    result = await record_review(db=test_db, quest_id="arrays_hashing_two_sum")
    assert result.success
    # No interview date -> normal cadence: first review -> REVIEW_INTERVALS[1] = 3.
    assert result.data["next_review_in_days"] == 3
