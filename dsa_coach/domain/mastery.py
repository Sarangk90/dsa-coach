"""Pure 4-Dimension DSA Mastery domain model (zero I/O).

Evaluates genuine interview readiness across four orthogonal signals:
1. Coverage & Derivation (0-40): solving core problems cleanly without hints.
2. Retention Stability (0-30): gentle decay when overdue; full credit requires
   passing spaced cold recalls (>=7d interval).
3. Blind Recognition (0-20): cold-recall pass rate without pattern labels.
4. Concept & Mistake Closure (0-10): understood concepts minus recurring mistakes.

Per-problem states progress honestly:
    not_started -> assisted / legacy -> cold_verified -> interview_proof
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Literal

from ..storage.models import PracticeEvent, QuestCompletion
from .memory_decay import classify_memory_state, completion_retrievability

ProblemMasteryState = Literal[
    "not_started", "assisted", "legacy", "cold_verified", "interview_proof"
]
PatternMasteryTier = Literal[
    "unseen", "starting", "building", "strong", "interview_proof"
]

INTERVIEW_PROOF_MIN_INTERVAL_DAYS = 7


@dataclass(frozen=True)
class PatternMasteryScore:
    """4-dimension mastery breakdown for a single DSA pattern."""

    overall: int
    tier: PatternMasteryTier
    coverage: int
    retention: int
    recognition: int
    concepts: int

    def to_dict(self) -> dict[str, int | str]:
        return {
            "overall": self.overall,
            "tier": self.tier,
            "coverage": self.coverage,
            "retention": self.retention,
            "recognition": self.recognition,
            "concepts": self.concepts,
        }


def classify_problem_mastery(
    completion: QuestCompletion | None,
    events: list[PracticeEvent],
    today: date | None = None,
) -> ProblemMasteryState:
    """Classify a single problem's honest mastery state from tracked evidence."""
    if completion is None:
        return "not_started"

    ref_today = today or date.today()
    # Sort oldest first regardless of caller order. A snooze changes the next
    # due date, never the gap the learner actually recalled across.
    ordered = sorted(events, key=lambda e: e.event_date)
    tracked = [e for e in ordered if e.assistance_tracked]
    has_clean_tracked_attempt = any(e.success and e.hints_used == 0 for e in tracked)
    if (
        len(ordered) >= 2
        and classify_memory_state(completion_retrievability(completion, ref_today))
        == "fresh"
    ):
        # Walk back through the current clean streak so an extra unaided review
        # within 7 days never revokes an already-earned spaced blind proof,
        # while any miss or assisted attempt resets it.
        for idx in range(len(ordered) - 1, 0, -1):
            curr = ordered[idx]
            if not (curr.assistance_tracked and curr.success and curr.hints_used == 0):
                break
            prev = ordered[idx - 1]
            elapsed = (curr.event_date.date() - prev.event_date.date()).days
            if (
                curr.event_type == "review"
                and curr.was_blind is True
                and elapsed >= INTERVIEW_PROOF_MIN_INTERVAL_DAYS
            ):
                return "interview_proof"

    if has_clean_tracked_attempt:
        return "cold_verified"

    if tracked:
        return "assisted"

    if not completion.success or completion.hints_used > 0:
        return "assisted"

    return "legacy"


_STATE_COVERAGE_WEIGHT: dict[str, float] = {
    "interview_proof": 1.0,
    "cold_verified": 0.9,
    "legacy": 0.65,
    "assisted": 0.45,
    "not_started": 0.0,
}


def compute_pattern_mastery(
    *,
    total_problems: int,
    problem_states: list[str],
    overdue_count: int,
    concepts_understood: int,
    concepts_total: int,
    recurring_mistakes: int,
    blind_passes: int = 0,
    blind_attempts: int = 0,
    avg_retrievability: float | None = None,
) -> PatternMasteryScore:
    """Compute a decay-aware 0-100 4-dimension mastery score for a pattern."""
    denom = max(1, total_problems)
    solved_states = [s for s in problem_states if s != "not_started"]
    solved_count = len(solved_states)
    proof_count = sum(1 for s in solved_states if s == "interview_proof")
    cold_plus_count = sum(
        1 for s in solved_states if s in ("cold_verified", "interview_proof")
    )
    legacy_count = sum(1 for s in solved_states if s == "legacy")

    # 1. Coverage & Derivation (0-40)
    weighted_coverage = sum(_STATE_COVERAGE_WEIGHT.get(s, 0.0) for s in solved_states)
    coverage = min(40, round(40 * (weighted_coverage / denom)))

    # 2. Retention Stability (0-30) — continuous FSRS decay when avg_retrievability is provided
    if solved_count == 0:
        retention = 0
    elif avg_retrievability is not None:
        clamped_r = max(0.0, min(1.0, float(avg_retrievability)))
        retention = min(30, round(30 * clamped_r))
    else:
        overdue_ratio = min(1.0, max(0, overdue_count) / solved_count)
        freshness = max(0.25, 1.0 - 0.65 * overdue_ratio)
        proof_ratio = min(1.0, proof_count / min(denom, max(2, solved_count)))
        retention = min(30, round(30 * freshness * (0.75 + 0.25 * proof_ratio)))

    # 3. Blind Recognition (0-20)
    if blind_attempts > 0:
        pass_rate = min(1.0, max(0, blind_passes) / blind_attempts)
        # Scale smoothly by sample confidence (2+ blind attempts unlock full weight).
        sample_factor = min(1.0, blind_attempts / 2.0)
        recognition = min(20, round(20 * pass_rate * (0.5 + 0.5 * sample_factor)))
    elif solved_count > 0:
        cold_ratio = cold_plus_count / denom
        legacy_ratio = legacy_count / denom
        recognition = min(20, round(20 * min(1.0, cold_ratio + 0.5 * legacy_ratio)))
    else:
        recognition = 0

    # 4. Concept & Mistake Closure (0-10)
    concept_ratio = (
        min(1.0, concepts_understood / concepts_total)
        if concepts_total > 0
        else (1.0 if solved_count > 0 else 0.0)
    )
    mistake_penalty = min(4, max(0, recurring_mistakes) * 2)
    concepts = max(0, min(10, round(10 * concept_ratio) - mistake_penalty))

    overall = max(0, min(100, coverage + retention + recognition + concepts))

    min_proof_needed = min(2, denom)
    fresh = (
        classify_memory_state(avg_retrievability) == "fresh"
        if avg_retrievability is not None
        else overdue_count == 0
    )
    if overall >= 80 and proof_count >= min_proof_needed and fresh:
        tier: PatternMasteryTier = "interview_proof"
    elif overall >= 65:
        tier = "strong"
    elif overall >= 30:
        tier = "building"
    elif solved_count > 0 or concepts_understood > 0:
        tier = "starting"
    else:
        tier = "unseen"

    return PatternMasteryScore(
        overall=overall,
        tier=tier,
        coverage=coverage,
        retention=retention,
        recognition=recognition,
        concepts=concepts,
    )
