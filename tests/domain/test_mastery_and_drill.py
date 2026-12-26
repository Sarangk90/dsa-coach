"""TDD tests for Milestone 4: 4-Dimension DSA Mastery & Curriculum-Backed Pattern Drill."""

from __future__ import annotations

from pathlib import Path

import pytest

from dsa_coach.domain.mastery import compute_pattern_mastery
from dsa_coach.services.dashboard_service import (
    get_dashboard_summary,
    get_pattern_roadmaps,
)
from dsa_coach.services.drill_service import generate_pattern_drill
from dsa_coach.storage.db import Database


def test_4d_pattern_mastery_rewards_retention_and_decays_gently_when_overdue():
    fresh = compute_pattern_mastery(
        total_problems=4,
        evidence=["interview_ready"] * 2 + ["verified"] * 2,
        recalls=[1.0] * 4,
        concepts_understood=3,
        concepts_total=3,
        recurring_mistakes=0,
        blind_passes=3,
        blind_attempts=3,
    )
    assert fresh.overall >= 85
    assert fresh.tier == "interview_ready"
    assert fresh.coverage <= 40
    assert fresh.retention <= 30
    assert fresh.recognition <= 20
    assert fresh.concepts <= 10

    # When 3 of 4 fade, memory points drop but do not go to 0.
    stale = compute_pattern_mastery(
        total_problems=4,
        evidence=["verified"] * 4,
        recalls=[1.0, 0.5, 0.5, 0.5],
        concepts_understood=3,
        concepts_total=3,
        recurring_mistakes=0,
        blind_passes=3,
        blind_attempts=3,
    )
    assert 40 < stale.overall < fresh.overall
    assert stale.retention < fresh.retention
    assert stale.tier != "interview_ready"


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
        assert "interview_ready_count" in summary["stats"]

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


def test_top_tier_needs_fresh_memory():
    def tier(recall):
        return compute_pattern_mastery(
            total_problems=3,
            evidence=["interview_ready", "interview_ready", "verified"],
            recalls=[recall] * 3,
            concepts_understood=1,
            concepts_total=1,
            recurring_mistakes=0,
        ).tier

    assert tier(0.9) == "interview_ready"
    assert tier(0.8) == "strong"
