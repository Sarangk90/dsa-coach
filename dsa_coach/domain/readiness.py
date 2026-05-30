"""Pure helpers for interview readiness and spaced-repetition scheduling.

No I/O, no DB, no env reads, no printing — safe to unit test in isolation.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta

# Weights for the three Google-L6 slices in the readiness estimate.
SLICE_WEIGHTS: tuple[float, float, float] = (0.5, 0.3, 0.2)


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
    slice_fractions: list[float],
    mastered_fraction: float,
    overdue_count: int,
) -> int:
    """Transparent readiness estimate (0-100). Always surfaced as an estimate.

    base = 0.7 * weighted slice coverage + 0.3 * fraction of patterns mastered,
    minus a small capped penalty for overdue reviews.
    """
    coverage = sum(w * f for w, f in zip(SLICE_WEIGHTS, slice_fractions, strict=False))
    base = 0.7 * coverage + 0.3 * mastered_fraction
    penalty = min(overdue_count, 10) * 0.015
    score = max(0.0, min(1.0, base - penalty))
    return round(score * 100)
