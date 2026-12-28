"""Tests for pure readiness/scheduling helpers."""

from datetime import date, datetime

from dsa_coach.domain.readiness import (
    classify_review_urgency,
    review_due_date,
)


def test_review_due_date_uses_completion_when_never_reviewed():
    due = review_due_date(datetime(2026, 5, 1, 10, 0), None, 3)
    assert due == date(2026, 5, 4)


def test_review_due_date_uses_last_reviewed_when_present():
    due = review_due_date(datetime(2026, 5, 1, 10, 0), datetime(2026, 5, 10, 9, 0), 7)
    assert due == date(2026, 5, 17)


def test_classify_review_urgency_buckets():
    today = date(2026, 5, 30)
    assert classify_review_urgency(date(2026, 5, 29), today) == "overdue"
    assert classify_review_urgency(date(2026, 5, 30), today) == "due_today"
    assert classify_review_urgency(date(2026, 5, 31), today) == "upcoming"
