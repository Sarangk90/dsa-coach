"""Pure helpers for interview readiness and spaced-repetition scheduling.

No I/O, no DB, no env reads, no printing — safe to unit test in isolation.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta

# How much overdue reviews can drag readiness down (retention floors at 1 - this).
MAX_RETENTION_PENALTY: float = 0.5


def review_due_date(
    completed_at: datetime,
    last_reviewed: datetime | None,
    next_review_in: int,
) -> date:
    """Date the next spaced-repetition review is due.

    Mirrors ``QuestMixin.get_due_reviews``: count ``next_review_in`` days from
    the most recent touch (last review if present, else first completion).
    """
    base = (last_reviewed or completed_at).date()
    return base + timedelta(days=next_review_in)


def classify_review_urgency(due: date, today: date) -> str:
    """Bucket a due date into ``'overdue' | 'due_today' | 'upcoming'``."""
    if due < today:
        return "overdue"
    if due == today:
        return "due_today"
    return "upcoming"


def pace_needed(remaining: int, days_left: int) -> float | None:
    """Problems/day needed to finish ``remaining`` in ``days_left`` (None if no time)."""
    if days_left <= 0:
        return None
    return round(remaining / days_left, 1)


def compute_readiness(
    solved_count: int,
    total_count: int,
    overdue_count: int,
) -> int:
    """Transparent readiness estimate (0-100). Always surfaced as an estimate.

    readiness = coverage * retention, where
      coverage  = solved_count / total_count   (how much of the curriculum is done)
      retention = 1 - MAX_RETENTION_PENALTY * (overdue_count / solved_count)
                  (stale reviews drag it down, but never below the floor)

    Real work always counts: a learner who has solved problems is never 0% just
    because reviews are overdue.
    """
    if total_count <= 0 or solved_count <= 0:
        return 0
    coverage = min(1.0, solved_count / total_count)
    overdue_ratio = min(1.0, overdue_count / solved_count)
    retention = 1.0 - MAX_RETENTION_PENALTY * overdue_ratio
    return round(100 * coverage * retention)


def compute_decay_readiness(total_count: int, retrievabilities: list[float]) -> int:
    """Decay-adjusted Live Readiness (0-100): expected cold recall across the curriculum today.

    Unlike ``compute_readiness`` (which floors retention at 50%), this sums each solved
    problem's current FSRS retrievability ``R(t, S)`` divided by ``total_count`` so
    studying 6 months ago honestly reflects rusty recall while preserving Ever Learned
    coverage separately.
    """
    if total_count <= 0 or not retrievabilities:
        return 0
    clamped_sum = sum(max(0.0, min(1.0, float(r))) for r in retrievabilities)
    return max(0, min(100, round(100.0 * (clamped_sum / total_count))))
