"""Tests for reschedule_review: moving a due date without recording a review."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from pathlib import Path

import pytest
import pytest_asyncio

from dsa_coach.storage.db import Database
from dsa_coach.storage.models import QuestCompletion
from dsa_coach.tools.progress_review import reschedule_review


@pytest_asyncio.fixture
async def test_db(tmp_path: Path):
    db = Database(tmp_path / "test.db")
    await db.connect()
    yield db
    await db.close()


async def _seed(
    db: Database,
    *,
    completed_at: datetime,
    user_id: str = "default",
    quest_id: str = "arrays_hashing_two_sum",
    last_reviewed: datetime | None = None,
    review_count: int = 0,
    next_review_in: int = 1,
) -> None:
    await db.upsert_quest_completion(
        QuestCompletion(
            id=f"{user_id}_{quest_id}",
            user_id=user_id,
            quest_id=quest_id,
            pattern_id="arrays_hashing",
            completed_at=completed_at,
            last_reviewed=last_reviewed,
            review_count=review_count,
            next_review_in=next_review_in,
        )
    )


@pytest.mark.asyncio
async def test_reschedule_review_quest_not_found_returns_error(test_db: Database):
    result = await reschedule_review(
        db=test_db, quest_id="not_real", next_review_in_days=1
    )
    assert result.success is False
    assert "not found in completions" in result.error


@pytest.mark.asyncio
async def test_reschedule_review_never_reviewed_anchors_on_completed_at(
    test_db: Database,
):
    completed_at = datetime.now() - timedelta(days=2)
    await _seed(test_db, completed_at=completed_at, last_reviewed=None)

    result = await reschedule_review(
        db=test_db, quest_id="arrays_hashing_two_sum", next_review_in_days=3
    )

    assert result.success
    expected_date = (date.today() + timedelta(days=3)).isoformat()
    assert result.data["next_review_date"] == expected_date
    assert result.data["next_review_in_days"] == 3

    completion = await test_db.get_quest_completion("default", "arrays_hashing_two_sum")
    due = (completion.last_reviewed or completion.completed_at).date() + timedelta(
        days=completion.next_review_in
    )
    assert due.isoformat() == expected_date


@pytest.mark.asyncio
async def test_reschedule_review_overdue_anchor_still_lands_on_target_date(
    test_db: Database,
):
    # Reviewed 5 days ago with a 1-day interval -> already overdue by 4 days.
    last_reviewed = datetime.now() - timedelta(days=5)
    await _seed(
        test_db,
        completed_at=last_reviewed - timedelta(days=10),
        last_reviewed=last_reviewed,
        review_count=2,
        next_review_in=1,
    )
    before = await test_db.get_quest_completion("default", "arrays_hashing_two_sum")

    result = await reschedule_review(
        db=test_db, quest_id="arrays_hashing_two_sum", next_review_in_days=1
    )

    assert result.success
    expected_date = (date.today() + timedelta(days=1)).isoformat()
    assert result.data["next_review_date"] == expected_date

    after = await test_db.get_quest_completion("default", "arrays_hashing_two_sum")
    # review_count, last_reviewed, and completed_at are untouched - no review happened.
    assert after.review_count == before.review_count == 2
    assert after.last_reviewed == before.last_reviewed
    assert after.completed_at == before.completed_at
    due = after.last_reviewed.date() + timedelta(days=after.next_review_in)
    assert due.isoformat() == expected_date


@pytest.mark.asyncio
async def test_reschedule_review_rejects_negative_days_without_writing(
    test_db: Database,
):
    await _seed(test_db, completed_at=datetime.now())

    result = await reschedule_review(
        db=test_db, quest_id="arrays_hashing_two_sum", next_review_in_days=-1
    )

    assert result.success is False
    assert "next_review_in_days" in result.error

    completion = await test_db.get_quest_completion("default", "arrays_hashing_two_sum")
    assert completion.next_review_in == 1  # unchanged from seed


@pytest.mark.asyncio
async def test_reschedule_review_does_not_log_a_practice_event(test_db: Database):
    await _seed(test_db, completed_at=datetime.now())

    await reschedule_review(
        db=test_db, quest_id="arrays_hashing_two_sum", next_review_in_days=2
    )

    events = await test_db.get_practice_events("default")
    assert events == []
