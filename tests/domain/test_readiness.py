"""Tests for pure readiness/scheduling helpers."""

from datetime import date, datetime

from dsa_coach.domain.readiness import (
    classify_review_urgency,
    compute_readiness,
    pace_needed,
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


def test_pace_needed():
    assert pace_needed(20, 10) == 2.0
    assert pace_needed(15, 7) == 2.1
    assert pace_needed(5, 0) is None


def test_compute_readiness_full_coverage_is_100():
    assert compute_readiness([1.0, 1.0, 1.0], 1.0, 0) == 100


def test_compute_readiness_partial_coverage():
    # coverage = 0.5*1 = 0.5; base = 0.7*0.5 = 0.35 -> 35
    assert compute_readiness([1.0, 0.0, 0.0], 0.0, 0) == 35


def test_compute_readiness_overdue_penalty_applies():
    # base = 1.0; penalty = min(10,10)*0.015 = 0.15 -> 0.85 -> 85
    assert compute_readiness([1.0, 1.0, 1.0], 1.0, 10) == 85
