"""Pure helpers for interview run-up review scheduling (Phase 1).

No I/O, no DB, no env reads, no printing — safe to unit test in isolation.

Phase 2 will add ``distribute_by_capacity`` (an explicit multi-pass schedule across all
problems with a daily target) alongside ``distribute_first_pass``; the even-fill +
group-split logic here is the reusable primitive.
"""

from __future__ import annotations

from datetime import date, timedelta

from ..constants import REVIEW_INTERVALS, WINDOW_REVIEW_INTERVALS


def distribute_first_pass(
    quest_ids: list[str],
    start_day: date,
    n_days: int = 6,
) -> dict[str, date]:
    """Assign each quest a first-review day, even per day, preserving input order.

    ``quest_ids`` must already be in the desired order (curriculum order, grouped by
    pattern). Days fill to an even target (earlier days take the +1 remainder); a group
    splits across consecutive days only when a day fills. Deterministic.
    """
    if not quest_ids or n_days <= 0:
        return {}
    total = len(quest_ids)
    base, rem = divmod(total, n_days)
    targets = [base + (1 if d < rem else 0) for d in range(n_days)]

    plan: dict[str, date] = {}
    idx = 0
    for d, target in enumerate(targets):
        day = start_day + timedelta(days=d)
        for _ in range(target):
            if idx >= total:
                return plan
            plan[quest_ids[idx]] = day
            idx += 1
    return plan


def next_review_interval(
    review_count: int,
    success: bool,
    today: date,
    deadline: date | None,
) -> int:
    """Days until the next review.

    While ``today < deadline`` the run-up uses a short uniform cadence
    (``WINDOW_REVIEW_INTERVALS``), capped by *graduating* to the normal cadence rather
    than pinning onto the deadline. Falls back to ``REVIEW_INTERVALS`` once the run-up is
    over or no deadline is set. ``review_count`` is the value *after* incrementing for
    this review (matches ``record_review``).
    """
    if not success:
        return 1

    normal = REVIEW_INTERVALS[min(review_count, len(REVIEW_INTERVALS) - 1)]
    if deadline is None or today >= deadline:
        return normal

    days_to_deadline = (deadline - today).days  # >= 1 in this branch
    win_idx = min(max(review_count - 1, 0), len(WINDOW_REVIEW_INTERVALS) - 1)
    interval = WINDOW_REVIEW_INTERVALS[win_idx]
    return interval if interval <= days_to_deadline else normal  # graduate, don't clamp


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
