"""Score of one pattern from the evidence of its problems (pure, zero I/O).

Four parts, 100 points:
1. Coverage (0-40): how much each problem in the pattern is proven.
2. Memory (0-30): current recall, over all problems in the pattern.
3. Blind recognition (0-20): blind recalls without help.
4. Concepts (0-10): understood concepts minus recurring mistakes.

``domain.credit`` decides the state and the evidence of one problem.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from .credit import EVIDENCE_WEIGHT
from .memory_decay import classify_memory_state

PatternMasteryTier = Literal[
    "unseen", "starting", "building", "strong", "interview_ready"
]


@dataclass(frozen=True)
class PatternMasteryScore:
    """The score of one pattern and its four parts."""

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


def compute_pattern_mastery(
    *,
    total_problems: int,
    evidence: Sequence[str],
    recalls: Sequence[float],
    concepts_understood: int,
    concepts_total: int,
    recurring_mistakes: int,
    blind_passes: int = 0,
    blind_attempts: int = 0,
) -> PatternMasteryScore:
    """Return the 0-100 score of a pattern.

    ``evidence`` has the best evidence of each problem, and ``recalls`` the
    current recall of each problem that has one. A claim has neither weight nor
    recall, so it adds nothing.
    """
    denom = max(1, total_problems)
    weights = [EVIDENCE_WEIGHT[e] for e in evidence]
    solved_count = sum(1 for w in weights if w > 0)
    ready_count = sum(1 for e in evidence if e == "interview_ready")
    verified_count = sum(1 for e in evidence if e in ("verified", "interview_ready"))
    one_proof_count = sum(1 for e in evidence if e in ("coded", "explained", "legacy"))

    # 1. Coverage (0-40)
    coverage = min(40, round(40 * sum(weights) / denom))

    # 2. Memory (0-30): all problems count, not only the solved ones
    remembered = sum(max(0.0, min(1.0, r)) for r in recalls)
    retention = min(30, round(30 * remembered / denom))

    # 3. Blind recognition (0-20)
    if blind_attempts > 0:
        pass_rate = min(1.0, max(0, blind_passes) / blind_attempts)
        # Scale smoothly by sample confidence (2+ blind attempts unlock full weight).
        sample_factor = min(1.0, blind_attempts / 2.0)
        recognition = min(20, round(20 * pass_rate * (0.5 + 0.5 * sample_factor)))
    else:
        proven = (verified_count + 0.5 * one_proof_count) / denom
        recognition = min(20, round(20 * proven))

    # 4. Concepts (0-10)
    concept_ratio = (
        min(1.0, concepts_understood / concepts_total)
        if concepts_total > 0
        else (1.0 if solved_count > 0 else 0.0)
    )
    mistake_penalty = min(4, max(0, recurring_mistakes) * 2)
    concepts = max(0, min(10, round(10 * concept_ratio) - mistake_penalty))

    overall = max(0, min(100, coverage + retention + recognition + concepts))

    fresh = bool(recalls) and (
        classify_memory_state(remembered / len(recalls)) == "fresh"
    )
    if overall >= 80 and ready_count >= min(2, denom) and fresh:
        tier: PatternMasteryTier = "interview_ready"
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
