"""Pure FSRS power-law memory decay & spaced-repetition math for DSA mastery (zero I/O).

Implements a two-layer cognitive retention model:
- Problem / Execution Stability (S_exec): exact invariants, bounds, edge cases.
- Pattern / Recognition Stability (S_rec): cold pattern spotting from unlabeled constraints.

Core FSRS power-law retrievability curve:
    R(t, S) = (1 + (19 / 81) * (t / S)) ** (-0.5)

At t == S, R(S, S) == 0.90 exactly, giving Stability S an intuitive meaning:
the number of days until cold recall probability drops to 90%.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date
from typing import Literal

from ..storage.models import PracticeEvent, QuestCompletion
from .credit import INDEPENDENT_CREDITS, is_earlier_solve, is_old_event

FSRS_FACTOR: float = 19.0 / 81.0
FSRS_DECAY: float = -0.5

DEFAULT_TARGET_RETENTION: float = 0.85
INTERVIEW_TARGET_RETENTION: float = 0.90

FRESH_THRESHOLD: float = 0.85
FADING_THRESHOLD: float = 0.60

MIN_STABILITY_DAYS: float = 1.0
MAX_STABILITY_DAYS: float = 365.0

MemoryState = Literal["fresh", "fading", "rusty"]


def compute_retrievability(days_elapsed: float, stability_days: float) -> float:
    """Return estimated cold-recall probability R in [0.0, 1.0] after ``days_elapsed``."""
    if days_elapsed <= 0.0:
        return 1.0
    s = max(0.5, float(stability_days))
    r = (1.0 + FSRS_FACTOR * (float(days_elapsed) / s)) ** FSRS_DECAY
    return max(0.0, min(1.0, float(r)))


def classify_memory_state(retrievability: float) -> MemoryState:
    """Map continuous retrievability into plain-English memory states."""
    if retrievability >= FRESH_THRESHOLD:
        return "fresh"
    if retrievability >= FADING_THRESHOLD:
        return "fading"
    return "rusty"


def initial_stability_for_solve(success: bool, hints_used: int) -> float:
    """Initial stability S (days) immediately after a first-time solve."""
    if not success:
        return MIN_STABILITY_DAYS
    if hints_used > 0:
        return 1.5
    return 4.0


def update_stability(
    current_stability: float,
    peak_stability: float,
    retrievability: float,
    *,
    success: bool,
    hints_used: int = 0,
) -> tuple[float, float]:
    """Update (stability_days, peak_stability_days) after a recall or recognition attempt.

    Rewards harder cold recalls (lower R -> larger growth), applies gentle growth on
    assisted passes, drops stability cleanly on misses, and honors the *savings effect*
    when relearning a previously strong memory trace after a long break.
    """
    cur_s = max(MIN_STABILITY_DAYS, float(current_stability))
    peak_s = max(cur_s, float(peak_stability))
    r = max(0.0, min(1.0, float(retrievability)))

    if not success:
        new_s = max(MIN_STABILITY_DAYS, cur_s * 0.35)
    elif hints_used > 0:
        new_s = max(2.0, cur_s * 1.15)
    else:
        growth = 1.8 + 1.4 * (1.0 - r)
        grown = cur_s * growth
        # Savings effect: refreshing a previously solid memory after a long gap
        # rebounds faster than starting from scratch.
        if r < FADING_THRESHOLD and peak_s > cur_s * 1.2:
            rebound_floor = min(peak_s * 0.75, 45.0)
            new_s = max(grown, rebound_floor)
        else:
            new_s = grown

    clamped_s = round(max(MIN_STABILITY_DAYS, min(MAX_STABILITY_DAYS, new_s)), 2)
    new_peak = round(max(peak_s, clamped_s), 2)
    return clamped_s, new_peak


def days_until_target_retention(
    stability_days: float,
    target_retention: float = DEFAULT_TARGET_RETENTION,
) -> int:
    """Exact inverse of R(t, S): days until retrievability crosses ``target_retention``."""
    target = max(0.50, min(0.98, float(target_retention)))
    s = max(MIN_STABILITY_DAYS, float(stability_days))
    days = s * (1.0 / FSRS_FACTOR) * ((target**-2.0) - 1.0)
    return max(1, min(180, round(days)))


def completion_retrievability(
    completion: QuestCompletion,
    today: date | None = None,
) -> float:
    """Compute today's retrievability R for a QuestCompletion."""
    ref_today = today or date.today()
    anchor = (completion.last_reviewed or completion.completed_at).date()
    elapsed = max(0, (ref_today - anchor).days)
    return compute_retrievability(float(elapsed), completion.stability_days)


def needs_refresh(events: Sequence[PracticeEvent]) -> bool:
    """True from a miss until an independent recall on a later calendar day."""
    missed = max((e.event_date for e in events if not e.success), default=None)
    if missed is None:
        return False
    return not any(
        e.success
        and e.event_date.date() > missed.date()
        and (e.credit in INDEPENDENT_CREDITS or is_old_event(e))
        for e in events
    )


def current_recall(
    completion: QuestCompletion,
    events: Sequence[PracticeEvent],
    today: date | None = None,
) -> float | None:
    """Recall to show and to score. ``None`` if the learner has only claims.

    ``completion_retrievability`` knows only the elapsed time, so it gives 100%
    right after a miss. Do not pass this value to ``update_stability``: the 0
    after a miss would make the next recall look like a very hard one.
    """
    if needs_refresh(events):
        return 0.0
    claims_only = events and all(e.credit == "self_reported" for e in events)
    if claims_only and not is_earlier_solve(events, completion):
        return None
    return completion_retrievability(completion, today)


def human_memory_summary(retrievability: float, stability_days: float) -> str:
    """Plain-English status description with zero raw math jargon."""
    state = classify_memory_state(retrievability)
    if state == "fresh":
        days = max(1, round(stability_days))
        if days >= 28:
            weeks = round(days / 7)
            return f"Solid for ~{weeks} weeks"
        if days >= 12:
            return f"Solid for ~{round(days / 7)} weeks"
        return f"Solid for ~{days}d"
    if state == "fading":
        return "Sweet spot to refresh now"
    return "Quick refresher will bring it back"


def estimate_stability_from_history(
    completion: QuestCompletion,
    events: list[PracticeEvent],
) -> tuple[float, float]:
    """Deterministically backfill (stability_days, peak_stability_days) from history.

    Replays chronological PracticeEvents when present; falls back to completion
    summary fields (hints_used, review_count, next_review_in) when events are sparse.
    """
    ordered = sorted(events, key=lambda e: e.event_date)
    if ordered:
        first = ordered[0]
        s = initial_stability_for_solve(first.success, first.hints_used)
        peak = s
        prev_date = first.event_date.date()
        for ev in ordered[1:]:
            elapsed = max(0, (ev.event_date.date() - prev_date).days)
            r = compute_retrievability(float(elapsed), s)
            s, peak = update_stability(
                s,
                peak,
                r,
                success=ev.success,
                hints_used=ev.hints_used,
            )
            prev_date = ev.event_date.date()
        # If completion recorded more reviews than stored practice_events (legacy v6 DBs),
        # account for the remaining unlogged historical reviews gently.
        logged_reviews = sum(1 for e in ordered if e.event_type == "review")
        extra_reviews = max(0, completion.review_count - logged_reviews)
        for _ in range(min(extra_reviews, 6)):
            s, peak = update_stability(s, peak, 0.85, success=True, hints_used=0)
        return round(s, 2), round(peak, 2)

    # Fallback when no practice_events exist for this completion.
    s = initial_stability_for_solve(completion.success, completion.hints_used)
    peak = s
    for _ in range(min(max(0, completion.review_count), 6)):
        s, peak = update_stability(s, peak, 0.85, success=True, hints_used=0)
    return round(s, 2), round(peak, 2)
