"""Pure helper for moving a review to another day.

No I/O, no DB, no env reads, no printing — safe to unit test in isolation.
"""

from __future__ import annotations

from datetime import date


def anchor_relative_interval(days_from_today: int, anchor: date, today: date) -> int:
    """Convert a caller-facing "N days from today" into the DB's anchor-relative
    ``next_review_in`` value (anchor = ``last_reviewed`` or ``completed_at``).

    ``QuestCompletion.next_review_in`` is always counted from the most recent
    touch (the anchor), which may be in the past for an overdue item. Callers
    that want "review this again in N days from *today*" (not from the
    anchor) need this conversion so the due-date formula
    (``anchor + next_review_in`` days) lands on ``today + days_from_today``.
    """
    return (today - anchor).days + days_from_today
