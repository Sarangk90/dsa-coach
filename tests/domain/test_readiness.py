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


def test_compute_readiness_zero_when_nothing_solved():
    assert compute_readiness(0, 90, 0) == 0


def test_compute_readiness_full_coverage_no_overdue_is_100():
    assert compute_readiness(90, 90, 0) == 100


def test_compute_readiness_credits_work_even_when_all_overdue():
    # 26/90 coverage = 0.2889; all overdue -> retention 0.5 -> ~14
    assert compute_readiness(26, 90, 26) == 14


def test_compute_readiness_full_credit_when_no_reviews_overdue():
    # 26/90 coverage = 0.2889; retention 1.0 -> ~29
    assert compute_readiness(26, 90, 0) == 29


def test_compute_readiness_coverage_caps_at_100():
    # more solved than counted (legacy ids) still caps at full coverage
    assert compute_readiness(120, 90, 0) == 100


def test_compute_readiness_overdue_ratio_caps_retention_at_half():
    # overdue can exceed solved (legacy) but retention floors at 0.5
    assert compute_readiness(10, 100, 50) == 5
