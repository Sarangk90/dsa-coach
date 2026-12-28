"""record_review should use the interview-aware cadence when an interview date is set."""

from datetime import datetime, timedelta
from pathlib import Path

import pytest
import pytest_asyncio

from dsa_coach.storage.db import Database
from dsa_coach.storage.models import QuestCompletion
from dsa_coach.tools.progress_review import record_review
from tests.attempt_helpers import prove, queue_session


@pytest_asyncio.fixture
async def test_db(tmp_path: Path):
    db = Database(tmp_path / "test.db")
    await db.connect()
    yield db
    await db.close()


def _in_days(days: int) -> str:
    return (datetime.now().date() + timedelta(days=days)).isoformat()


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
    await prove(test_db)
    # The final fourteen days use the tighter target.
    interview = (datetime.now().date() + timedelta(days=14)).isoformat()
    await test_db.set_interview_date("default", interview)

    result = await record_review(db=test_db, quest_id="arrays_hashing_two_sum")
    assert result.success
    # First review in interview run-up uses tighter target retention (0.90 -> 4d vs 6d normal).
    assert result.data["next_review_date"] == _in_days(4)


@pytest.mark.asyncio
async def test_record_review_falls_back_to_normal_without_interview_date(
    test_db: Database,
):
    await _seed(test_db)
    await prove(test_db)
    result = await record_review(db=test_db, quest_id="arrays_hashing_two_sum")
    assert result.success
    # No interview date -> FSRS target retention 0.85 (6d on initial S=2.0 -> 3.6d).
    assert result.data["next_review_date"] == _in_days(6)


@pytest.mark.asyncio
async def test_record_review_explicit_override_bypasses_normal_cadence(
    test_db: Database,
):
    await _seed(test_db)
    await prove(test_db)
    result = await record_review(
        db=test_db,
        quest_id="arrays_hashing_two_sum",
        success=True,
        next_review_in_days=4,
    )
    assert result.success
    # Normal cadence for a first review would be REVIEW_INTERVALS[1] = 3, not 4.
    assert result.data["next_review_date"] == _in_days(4)


@pytest.mark.asyncio
async def test_record_review_explicit_override_wins_even_on_failure(
    test_db: Database,
):
    await _seed(test_db)
    session = await queue_session(test_db)
    result = await record_review(
        db=test_db,
        quest_id="arrays_hashing_two_sum",
        session_id=session.id,
        success=False,
        next_review_in_days=4,
    )
    assert result.success
    # Without the override, a failed review would force next_review_in_days == 1.
    assert result.data["next_review_date"] == _in_days(4)


@pytest.mark.asyncio
async def test_record_review_rejects_negative_override_without_writing(
    test_db: Database,
):
    await _seed(test_db)
    result = await record_review(
        db=test_db,
        quest_id="arrays_hashing_two_sum",
        next_review_in_days=-1,
    )
    assert result.success is False
    assert "next_review_in_days" in result.error

    completion = await test_db.get_quest_completion("default", "arrays_hashing_two_sum")
    assert completion.review_count == 0


@pytest.mark.asyncio
async def test_record_review_without_evidence_saves_nothing(test_db: Database):
    await _seed(test_db)
    result = await record_review(db=test_db, quest_id="arrays_hashing_two_sum")
    assert (result.data["status"], result.data["credit"]) == ("nothing", None)
    assert await test_db.get_practice_events("default") == []


@pytest.mark.asyncio
async def test_coach_cannot_record_a_miss_outside_a_review(test_db: Database):
    await _seed(test_db)
    result = await record_review(
        db=test_db, quest_id="arrays_hashing_two_sum", success=False
    )
    assert result.success is False and "Miss button" in result.error
    assert await test_db.get_practice_events("default") == []
