"""Unit tests for interview run-up review scheduling."""

from collections import Counter
from datetime import date

from dsa_coach.domain.review_scheduling import (
    distribute_first_pass,
    next_review_interval,
)


def test_distribute_first_pass_even_counts_and_order():
    quests = [f"q{i}" for i in range(32)]
    plan = distribute_first_pass(quests, start_day=date(2026, 6, 8), n_days=6)
    assert len(plan) == 32
    days = [plan[q] for q in quests]
    # input order preserved (earlier quests on earlier-or-equal days)
    assert days == sorted(days)
    counts = sorted(Counter(days).values())
    assert counts[-1] - counts[0] <= 1
    # 32 = 6*5 + 2 -> earlier days take the remainder: 6,6,5,5,5,5
    assert Counter(days)[date(2026, 6, 8)] == 6
    assert Counter(days)[date(2026, 6, 13)] == 5


def test_distribute_first_pass_empty():
    assert distribute_first_pass([], start_day=date(2026, 6, 8)) == {}


def test_next_review_interval_run_up_progression():
    today, deadline = date(2026, 6, 8), date(2026, 6, 20)
    assert next_review_interval(1, True, today, deadline) == 2
    assert next_review_interval(2, True, today, deadline) == 4
    assert next_review_interval(3, True, today, deadline) == 6
    assert next_review_interval(5, True, today, deadline) == 6


def test_next_review_interval_graduates_instead_of_clamping():
    # 2 days before deadline, the 6-day window interval would overshoot -> graduate.
    today, deadline = date(2026, 6, 18), date(2026, 6, 20)
    # review_count 3 -> window wants 6 > 2 days left -> normal[min(3,4)] = 14
    assert next_review_interval(3, True, today, deadline) == 14


def test_next_review_interval_failure_returns_one_even_at_deadline():
    assert next_review_interval(3, False, date(2026, 6, 8), date(2026, 6, 20)) == 1
    assert next_review_interval(3, False, date(2026, 6, 20), date(2026, 6, 20)) == 1
    assert next_review_interval(3, False, date(2026, 6, 8), None) == 1


def test_next_review_interval_after_deadline_uses_normal():
    today, deadline = date(2026, 6, 21), date(2026, 6, 20)
    assert next_review_interval(1, True, today, deadline) == 3  # REVIEW_INTERVALS[1]
    assert next_review_interval(0, True, today, deadline) == 1  # REVIEW_INTERVALS[0]


def test_next_review_interval_no_deadline_uses_normal():
    today = date(2026, 6, 8)
    assert next_review_interval(2, True, today, None) == 7  # REVIEW_INTERVALS[2]
