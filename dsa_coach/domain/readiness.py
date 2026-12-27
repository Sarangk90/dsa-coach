"""Pure helpers for interview readiness and spaced-repetition scheduling.

No I/O, no DB, no env reads, no printing — safe to unit test in isolation.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta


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


def compute_decay_readiness(total_count: int, retrievabilities: list[float]) -> int:
    """Decay-adjusted Live Readiness (0-100): expected cold recall across the curriculum today.

    Sums each solved problem's current FSRS retrievability ``R(t, S)`` divided by ``total_count`` so
    studying 6 months ago honestly reflects rusty recall while preserving Ever Learned
    coverage separately.
    """
    if total_count <= 0 or not retrievabilities:
        return 0
    clamped_sum = sum(max(0.0, min(1.0, float(r))) for r in retrievabilities)
    return max(0, min(100, round(100.0 * (clamped_sum / total_count))))
