"""Unit tests for moving a review to another day."""

from datetime import date

from dsa_coach.domain.review_scheduling import anchor_relative_interval


def test_anchor_relative_interval_anchor_is_today_passes_through():
    today = date(2026, 6, 8)
    assert anchor_relative_interval(1, anchor=today, today=today) == 1
    assert anchor_relative_interval(4, anchor=today, today=today) == 4


def test_anchor_relative_interval_anchor_in_the_past_adds_makeup_days():
    # Anchor 3 days ago (already overdue) -> pushing to "1 day from today"
    # must land on today + 1, so the stored interval absorbs the 3 make-up days.
    anchor = date(2026, 6, 5)
    today = date(2026, 6, 8)
    assert anchor_relative_interval(1, anchor=anchor, today=today) == 4


def test_anchor_relative_interval_zero_offset_means_due_today():
    anchor = date(2026, 6, 5)
    today = date(2026, 6, 8)
    assert anchor_relative_interval(0, anchor=anchor, today=today) == 3
