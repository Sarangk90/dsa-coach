"""TDD tests for Milestone 4: 4-Dimension DSA Mastery & Curriculum-Backed Pattern Drill."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from pathlib import Path

import pytest

from dsa_coach.domain.mastery import (
    classify_problem_mastery,
    compute_pattern_mastery,
)
from dsa_coach.services.dashboard_service import (
    get_dashboard_summary,
    get_pattern_roadmaps,
)
from dsa_coach.services.drill_service import generate_pattern_drill
from dsa_coach.storage.db import Database
from dsa_coach.storage.models import PracticeEvent, QuestCompletion


def _comp(
    qid: str,
    *,
    days_ago: int = 1,
    next_review_in: int = 7,
    hints_used: int = 0,
    success: bool = True,
    review_count: int = 0,
) -> QuestCompletion:
    now = datetime.now()
    when = now - timedelta(days=days_ago)
    return QuestCompletion(
        id=f"default_{qid}",
        user_id="default",
        quest_id=qid,
        pattern_id="sliding_window",
        completed_at=when,
        last_reviewed=when,
        next_review_in=next_review_in,
        hints_used=hints_used,
        success=success,
        review_count=review_count,
    )


def _ev(
    qid: str,
    *,
    event_type: str = "solve",
    success: bool = True,
    hints_used: int = 0,
    assistance_tracked: bool = True,
    was_blind: bool | None = None,
    days_ago: int = 0,
) -> PracticeEvent:
    return PracticeEvent(
        id=f"ev_{qid}_{event_type}_{days_ago}",
        user_id="default",
        quest_id=qid,
        pattern_id="sliding_window",
        event_type=event_type,
        event_date=datetime.now() - timedelta(days=days_ago),
        success=success,
        hints_used=hints_used,
        assistance_tracked=assistance_tracked,
        was_blind=was_blind,
    )


def test_problem_mastery_distinguishes_cold_verified_from_interview_proof():
    today = date.today()
    # Fresh cold solve (interval 1d) -> cold_verified, NOT yet interview_proof.
    c1 = _comp("q1", days_ago=0, next_review_in=1)
    assert (
        classify_problem_mastery(c1, [_ev("q1", event_type="solve")], today)
        == "cold_verified"
    )

    # Passed cold spaced recall with >= 7d interval and not overdue -> interview_proof!
    c2 = _comp("q2", days_ago=1, next_review_in=14, review_count=3)
    ev2 = [
        _ev("q2", event_type="solve", days_ago=10),
        _ev("q2", event_type="review", days_ago=1, was_blind=True),
    ]
    assert classify_problem_mastery(c2, ev2, today) == "interview_proof"

    # A real delayed recall fades with memory, independent of the next due date.
    assert (
        classify_problem_mastery(c2, ev2, today + timedelta(days=20)) == "cold_verified"
    )

    # Pre-v8 legacy completion stays honest "legacy".
    c3 = _comp("q3", days_ago=5, next_review_in=7)
    assert (
        classify_problem_mastery(
            c3, [_ev("q3", event_type="solve", assistance_tracked=False)], today
        )
        == "legacy"
    )


def test_4d_pattern_mastery_rewards_retention_and_decays_gently_when_overdue():
    fresh = compute_pattern_mastery(
        total_problems=4,
        problem_states=[
            "interview_proof",
            "interview_proof",
            "cold_verified",
            "cold_verified",
        ],
        overdue_count=0,
        concepts_understood=3,
        concepts_total=3,
        recurring_mistakes=0,
        blind_passes=3,
        blind_attempts=3,
    )
    assert fresh.overall >= 85
    assert fresh.tier == "interview_proof"
    assert fresh.coverage <= 40
    assert fresh.retention <= 30
    assert fresh.recognition <= 20
    assert fresh.concepts <= 10

    # When 3 of 4 go overdue, retention softens gently (not wiped to 0) and tier drops below interview_proof.
    stale = compute_pattern_mastery(
        total_problems=4,
        problem_states=[
            "cold_verified",
            "cold_verified",
            "cold_verified",
            "cold_verified",
        ],
        overdue_count=3,
        concepts_understood=3,
        concepts_total=3,
        recurring_mistakes=0,
        blind_passes=3,
        blind_attempts=3,
    )
    assert 40 < stale.overall < fresh.overall
    assert stale.retention < fresh.retention
    assert stale.tier != "interview_proof"


def test_curriculum_backed_pattern_drill_covers_many_patterns_and_never_leaks_pattern_name():
    # Requesting 10 items works across curriculum (previously capped at 8 hardcoded cards!).
    items = generate_pattern_drill(count=10, weak_patterns=["sliding_window", "graphs"])
    assert len(items) == 10
    seen_qids = set()
    for item in items:
        assert item["quest_id"]
        assert item["quest_id"] not in seen_qids
        seen_qids.add(item["quest_id"])
        assert len(item["choices"]) == 4
        choice_ids = {c["pattern_id"] for c in item["choices"]}
        assert item["correct_pattern_id"] in choice_ids
        # Prompt snippet must never leak the correct pattern name verbatim.
        correct_name = next(
            c["pattern_name"]
            for c in item["choices"]
            if c["pattern_id"] == item["correct_pattern_id"]
        )
        assert correct_name.lower() not in item["prompt_snippet"].lower()


@pytest.mark.asyncio
async def test_dashboard_and_roadmaps_expose_4d_mastery_and_readiness(tmp_path: Path):
    async with Database(tmp_path / "mastery_api.db") as db:
        summary = await get_dashboard_summary(
            db, user_id="default", source="fast_track"
        )
        assert "readiness_score" in summary["stats"]
        assert "interview_proof_count" in summary["stats"]

        roadmaps = await get_pattern_roadmaps(
            db, user_id="default", source="fast_track"
        )
        assert roadmaps
        first = roadmaps[0]
        assert "mastery_breakdown" in first
        bd = first["mastery_breakdown"]
        assert set(bd.keys()) >= {
            "overall",
            "tier",
            "coverage",
            "retention",
            "recognition",
            "concepts",
        }


@pytest.mark.parametrize("interval", [0, 1, 7, 30])
def test_scheduling_cannot_promote_an_attempt(interval):
    c = _comp("q", days_ago=1, next_review_in=interval)
    first = _ev("q", days_ago=8)
    last = _ev("q", event_type="review", was_blind=True, days_ago=1)
    assert classify_problem_mastery(c, [first, last]) == "interview_proof"
    for history in (
        [last],
        [first, _ev("q", days_ago=7), last],
        [first, last.model_copy(update={"was_blind": False})],
        [first, last.model_copy(update={"was_blind": None})],
        [first, last.model_copy(update={"hints_used": 1})],
        [first, last, _ev("q", event_type="review", success=False)],
        [first, last, _ev("q", event_type="review", was_blind=True, hints_used=1)],
    ):
        assert classify_problem_mastery(c, history) != "interview_proof"


def test_extra_clean_blind_review_preserves_interview_proof_and_handles_unsorted_events():
    c = _comp("q", days_ago=0, next_review_in=14)
    solve = _ev("q", event_type="solve", days_ago=12)
    spaced_proof = _ev("q", event_type="review", was_blind=True, days_ago=2)
    bonus_clean = _ev("q", event_type="review", was_blind=True, days_ago=0)

    # Extra unaided review 2 days after earning spaced blind proof must not downgrade it.
    assert (
        classify_problem_mastery(c, [solve, spaced_proof, bonus_clean])
        == "interview_proof"
    )
    # Pure domain classifier handles unsorted input identically.
    assert (
        classify_problem_mastery(c, [bonus_clean, solve, spaced_proof])
        == "interview_proof"
    )
    # Any assisted review or miss after proof resets it.
    assisted_after = _ev(
        "q", event_type="review", was_blind=True, hints_used=1, days_ago=0
    )
    assert (
        classify_problem_mastery(c, [solve, spaced_proof, assisted_after])
        == "cold_verified"
    )


@pytest.mark.parametrize("overdue", [0, 1])
def test_pattern_tier_uses_memory_freshness_when_available(overdue):
    def tier(retrievability):
        return compute_pattern_mastery(
            total_problems=3,
            problem_states=["interview_proof", "interview_proof", "cold_verified"],
            overdue_count=overdue,
            concepts_understood=1,
            concepts_total=1,
            recurring_mistakes=0,
            avg_retrievability=retrievability,
        ).tier

    assert tier(0.9) == "interview_proof"
    assert tier(0.8) == "strong"
