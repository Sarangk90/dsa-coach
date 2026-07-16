"""Unit tests for the Phase C pure helpers that back the v2 prompt's computed
scaffolding-tier and interview-mode lines (dsa_coach/ai/student_context.py).

Both helpers are pure (no I/O, no env reads, no clock reads unless `today`
is omitted) so every boundary can be tested in isolation, per repo
convention (see dsa_coach/domain/review_scheduling.py).
"""

from __future__ import annotations

from datetime import date
from types import SimpleNamespace

import pytest

from dsa_coach.ai import student_context as student_context_mod
from dsa_coach.ai.student_context import (
    _compute_interview_mode,
    _compute_scaffolding_tier,
    _format_today_line,
)


def _pattern(pattern_id: str, progress: int):
    return SimpleNamespace(pattern_id=pattern_id, progress=progress)


# --- _compute_scaffolding_tier ---


def test_scaffolding_tier_no_patterns_started_flags_assessment_needed():
    line = _compute_scaffolding_tier(None, [])
    assert "no active focus" in line
    assert "assess before scaffolding" in line


def test_scaffolding_tier_uses_current_focus_pattern_progress():
    patterns = [_pattern("sliding_window", 40), _pattern("graphs", 90)]
    line = _compute_scaffolding_tier("sliding_window", patterns)
    assert "DEVELOPING" in line
    assert "30-55%" in line


def test_scaffolding_tier_falls_back_to_average_when_no_current_pattern():
    patterns = [_pattern("sliding_window", 20), _pattern("graphs", 40)]
    # average = 30 -> DEVELOPING tier (>= 30)
    line = _compute_scaffolding_tier(None, patterns)
    assert "DEVELOPING" in line


def test_scaffolding_tier_treats_unassessed_focus_pattern_as_beginner():
    """A focus pattern with no recorded progress row is fresh/untouched -
    treat it as 0% rather than diluting with the average of other patterns,
    since scaffolding should match what's actually being taught right now."""
    patterns = [_pattern("graphs", 95)]
    line = _compute_scaffolding_tier("dynamic_programming", patterns)
    assert "BEGINNER" in line


def test_scaffolding_tier_boundaries_are_inclusive_on_the_lower_edge():
    cases = [
        (0, "BEGINNER"),
        (29, "BEGINNER"),
        (30, "DEVELOPING"),
        (54, "DEVELOPING"),
        (55, "PROFICIENT"),
        (74, "PROFICIENT"),
        (75, "ADVANCED"),
        (89, "ADVANCED"),
        (90, "EXPERT"),
        (100, "EXPERT"),
    ]
    for progress, expected_tier in cases:
        line = _compute_scaffolding_tier("p", [_pattern("p", progress)])
        assert expected_tier in line, f"progress={progress} expected {expected_tier}"


def test_scaffolding_tier_line_is_a_single_line():
    line = _compute_scaffolding_tier("p", [_pattern("p", 10)])
    assert "\n" not in line


# --- _format_today_line ---


def test_today_line_uses_injected_date():
    line = _format_today_line(today=date(2026, 7, 16))
    assert line == "Today: 2026-07-16 (Thursday)"


def test_today_line_is_a_single_line():
    line = _format_today_line(today=date(2026, 1, 1))
    assert "\n" not in line


# --- _compute_interview_mode ---


def test_interview_mode_no_date_set_defaults_to_deep_learning():
    line = _compute_interview_mode(None)
    assert "no date set" in line
    assert "DEEP LEARNING" in line


def test_interview_mode_malformed_date_falls_back_gracefully():
    line = _compute_interview_mode("not-a-date")
    assert "DEEP LEARNING" in line


def test_interview_mode_bands_match_original_timeline_boundaries():
    today = date(2026, 1, 1)
    cases = [
        (57, "DEEP LEARNING"),
        (56, "BALANCED"),
        (29, "BALANCED"),
        (28, "SIMULATION"),
        (15, "SIMULATION"),
        (14, "CONFIDENCE"),
        (2, "CONFIDENCE"),
        (1, "NO NEW PROBLEMS"),
        (0, "NO NEW PROBLEMS"),
        (-3, "NO NEW PROBLEMS"),
    ]
    for days_left, expected in cases:
        target = today.fromordinal(today.toordinal() + days_left)
        line = _compute_interview_mode(target.isoformat(), today=today)
        assert expected in line, (
            f"days_left={days_left} expected {expected!r} in {line!r}"
        )


def test_interview_mode_preserves_slice_focus_guidance():
    """Slice-focus phrasing from the deleted <interview_timeline> table must
    survive in the computed line, not just disappear with the table."""
    today = date(2026, 1, 1)
    balanced = _compute_interview_mode(
        today.fromordinal(today.toordinal() + 40).isoformat(), today=today
    )
    assert "Slice 1 + 2" in balanced

    simulation = _compute_interview_mode(
        today.fromordinal(today.toordinal() + 20).isoformat(), today=today
    )
    assert "Slice 1 only" in simulation


def test_interview_mode_line_is_a_single_line():
    line = _compute_interview_mode(None)
    assert "\n" not in line


# --- build_student_context wiring: computed lines only appear for v2 ---


class _FakeDB:
    def __init__(self, interview_date: str | None = None, current_pattern="graphs"):
        self._interview_date = interview_date
        self._current_pattern = current_pattern

    async def get_or_create_profile(self, _user_id):
        return SimpleNamespace(name="Alice", interview_date=self._interview_date)

    async def get_all_pattern_progress(self, _user_id):
        return [_pattern("graphs", 65)]

    async def get_due_reviews(self, _user_id):
        return []

    async def get_recent_mistakes(self, _user_id, limit=5):
        return []

    async def get_recurring_mistake_types(self, _user_id):
        return []

    async def get_struggling_concepts(self, _user_id):
        return []

    async def get_mastered_concepts(self, _user_id):
        return []

    async def get_recent_milestones(self, _user_id, days=7):
        return []

    async def get_latest_session(self, _user_id):
        return SimpleNamespace(
            session_type="practice",
            current_pattern=self._current_pattern,
            current_quest="q1",
        )

    async def get_weekly_activity(self, _user_id):
        return {}


async def _fake_slice_progress(_db, _user_id):
    return {
        "slice-1": {"done": 1, "total": 2},
        "slice-2": {"done": 0, "total": 2},
        "slice-3": {"done": 0, "total": 2},
    }


@pytest.mark.asyncio
async def test_build_student_context_omits_computed_lines_when_v2_disabled(
    monkeypatch,
):
    monkeypatch.delenv("COACH_PROMPT_V2", raising=False)
    monkeypatch.setattr(
        student_context_mod, "_compute_slice_progress", _fake_slice_progress
    )
    context = await student_context_mod.build_student_context(_FakeDB(), "u1")
    assert "SCAFFOLDING:" not in context
    assert "INTERVIEW MODE:" not in context


@pytest.mark.asyncio
async def test_build_student_context_always_includes_today_line(monkeypatch):
    monkeypatch.delenv("COACH_PROMPT_V2", raising=False)
    monkeypatch.setattr(
        student_context_mod, "_compute_slice_progress", _fake_slice_progress
    )
    context = await student_context_mod.build_student_context(_FakeDB(), "u1")
    assert "Today: " in context


@pytest.mark.asyncio
async def test_build_student_context_includes_today_line_when_v2_enabled(
    monkeypatch,
):
    monkeypatch.setenv("COACH_PROMPT_V2", "1")
    monkeypatch.setattr(
        student_context_mod, "_compute_slice_progress", _fake_slice_progress
    )
    context = await student_context_mod.build_student_context(_FakeDB(), "u1")
    assert "Today: " in context


@pytest.mark.asyncio
async def test_build_student_context_injects_computed_lines_when_v2_enabled(
    monkeypatch,
):
    monkeypatch.setenv("COACH_PROMPT_V2", "1")
    monkeypatch.setattr(
        student_context_mod, "_compute_slice_progress", _fake_slice_progress
    )
    context = await student_context_mod.build_student_context(
        _FakeDB(interview_date="2026-03-01", current_pattern="graphs"), "u1"
    )
    assert "SCAFFOLDING: PROFICIENT" in context
    assert "INTERVIEW MODE:" in context
