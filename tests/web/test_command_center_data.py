"""Tests for Command Center data aggregators."""

from datetime import date, datetime, timedelta
from unittest.mock import MagicMock

from dsa_coach.storage.models import QuestCompletion


def test_get_countdown_none_when_no_interview_date():
    from dsa_coach.web.data import get_countdown

    mock_db = MagicMock()
    mock_db.get_interview_date.return_value = None
    assert get_countdown(mock_db) is None


def test_get_countdown_computes_days_left():
    from dsa_coach.web.data import get_countdown

    target = date.today() + timedelta(days=15)
    mock_db = MagicMock()
    mock_db.get_interview_date.return_value = target.isoformat()

    result = get_countdown(mock_db)
    assert result is not None
    assert result["days_left"] == 15
    assert result["interview_date"] == target.isoformat()


def test_get_review_queue_buckets_by_urgency():
    from dsa_coach.web.data import get_review_queue

    today = datetime.now()
    mock_db = MagicMock()
    mock_db.get_completed_quests.return_value = [
        # last reviewed 10 days ago, interval 3 -> overdue
        QuestCompletion(
            id="t1",
            quest_id="q_overdue",
            pattern_id="p1",
            completed_at=today - timedelta(days=20),
            last_reviewed=today - timedelta(days=10),
            next_review_in=3,
        ),
        # completed today, interval 1 -> upcoming (due tomorrow)
        QuestCompletion(
            id="t2",
            quest_id="q_upcoming",
            pattern_id="p2",
            completed_at=today,
            last_reviewed=today,
            next_review_in=1,
        ),
    ]

    queue = get_review_queue(mock_db)
    assert [r["quest_id"] for r in queue["overdue"]] == ["q_overdue"]
    assert [r["quest_id"] for r in queue["upcoming"]] == ["q_upcoming"]
    assert queue["due_today"] == []
