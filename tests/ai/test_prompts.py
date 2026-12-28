"""Regression tests for student-context prompt helpers."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from dsa_coach.ai import prompts
from dsa_coach.ai import student_context as student_context_mod
from dsa_coach.services.dashboard_service import PatternStanding
from dsa_coach.storage.db import Database
from dsa_coach.storage.models import QuestCompletion, Session


def test_format_mastery_snapshot_sorts_and_labels_levels():
    patterns = [
        PatternStanding("graphs", 5, 14, 2, 0, 35, False),
        PatternStanding("arrays_hashing", 6, 6, 6, 3, 85, True),
    ]

    formatted = student_context_mod._format_mastery_snapshot(patterns)  # noqa: SLF001
    lines = formatted.splitlines()

    assert lines == [
        "- Arrays Hashing: 85% (6 of 6 solved, 6 coded, MASTERED)",
        "- Graphs: 35% (5 of 14 solved, 2 coded)",
    ]


def test_format_helpers():
    assert student_context_mod._format_current_session(None) == "No active session."  # noqa: SLF001

    session = Session(
        id="s",
        session_type="practice",
        current_pattern="sliding_window",
        current_quest="q1",
    )
    current = student_context_mod._format_current_session(session)  # noqa: SLF001
    assert "Type: practice" in current
    assert "Pattern: Sliding Window" in current
    assert "Quest: q1" in current

    mistakes = student_context_mod._format_mistakes(  # noqa: SLF001
        [{"type": "off_by_one", "count": 3, "patterns": ["arrays_hashing"]}]
    )
    assert "Off By One (x3)" in mistakes

    due = student_context_mod._format_due_reviews(  # noqa: SLF001
        [
            QuestCompletion(id="1", quest_id="q1", pattern_id="graphs"),
            QuestCompletion(id="2", quest_id="q2", pattern_id="trees"),
        ]
    )
    assert "q1 (Graphs)" in due
    assert "q2 (Trees)" in due

    assert (
        student_context_mod._get_current_slice(  # noqa: SLF001
            {
                "slice-1": {"done": 2, "total": 2},
                "slice-2": {"done": 1, "total": 3},
                "slice-3": {"done": 0, "total": 4},
            }
        )
        == "SLICE-2"
    )


@pytest.mark.asyncio
async def test_compute_slice_progress_handles_missing_file(monkeypatch, tmp_path):
    fake_prompts = tmp_path / "pkg" / "dsa_coach" / "ai" / "student_context.py"
    fake_prompts.parent.mkdir(parents=True, exist_ok=True)
    fake_prompts.write_text("# placeholder")
    monkeypatch.setattr(student_context_mod, "__file__", str(fake_prompts))

    class FakeDB:
        async def get_completed_quests(self, _user_id):
            return []

    result = await student_context_mod._compute_slice_progress(FakeDB(), "u1")  # noqa: SLF001
    assert result == {
        "slice-1": {"total": 0, "done": 0},
        "slice-2": {"total": 0, "done": 0},
        "slice-3": {"total": 0, "done": 0},
    }


@pytest.mark.asyncio
async def test_compute_slice_progress_reads_slice_tags(monkeypatch, tmp_path):
    fake_prompts = tmp_path / "dsa_coach" / "ai" / "student_context.py"
    fake_prompts.parent.mkdir(parents=True, exist_ok=True)
    fake_prompts.write_text("# placeholder")

    quests = tmp_path / "quests.json"
    quests.write_text(
        """
{
  "curriculum": {
    "fast_track": [
      {
        "pattern_id": "arrays_hashing",
        "concepts": [
          {
            "practice_problems": [
              {"problem_id": "q_slice_1", "tags": ["slice-1"]},
              {"problem_id": "q_slice_2", "tags": ["slice-2"]}
            ]
          }
        ]
      }
    ]
  }
}
""".strip()
    )

    monkeypatch.setattr(student_context_mod, "__file__", str(fake_prompts))

    class FakeDB:
        async def get_completed_quests(self, _user_id):
            return [
                SimpleNamespace(quest_id="q_slice_1", success=True),
                SimpleNamespace(quest_id="q_slice_2", success=False),
            ]

    result = await student_context_mod._compute_slice_progress(FakeDB(), "u1")  # noqa: SLF001
    assert result["slice-1"] == {"total": 1, "done": 1}
    assert result["slice-2"] == {"total": 1, "done": 0}
    assert result["slice-3"] == {"total": 0, "done": 0}


@pytest.mark.asyncio
async def test_build_student_context_includes_key_sections(monkeypatch, tmp_path):
    async def fake_standings(*_args):
        return {"graphs": PatternStanding("graphs", 9, 14, 0, 0, 65, False)}

    monkeypatch.setattr(student_context_mod, "get_pattern_standings", fake_standings)

    async def fake_slice_progress(_db, _user_id):
        return {
            "slice-1": {"done": 3, "total": 3},
            "slice-2": {"done": 1, "total": 4},
            "slice-3": {"done": 0, "total": 5},
        }

    monkeypatch.setattr(
        student_context_mod, "_compute_slice_progress", fake_slice_progress
    )

    async with Database(tmp_path / "context.db") as db:
        for _ in range(2):
            await db.add_mistake("u1", "q1", "graphs", "edge_case", "Empty graph")
        await db.create_session(
            user_id="u1",
            session_type="practice",
            current_pattern="graphs",
            current_quest="q1",
        )

        async def milestones(_user_id, days=7):
            return [{"description": "Mastered Arrays", "achieved_at": "2026-02-01"}]

        monkeypatch.setattr(db, "get_recent_milestones", milestones)
        context = await student_context_mod.build_student_context(db, "u1")
    assert "YOUR STUDENT: DSA Learner" in context
    assert "Quest: q1" in context
    assert "Current Focus: SLICE-2" in context
    assert "Mastered Arrays (2026-02-01)" in context
    assert "edge_case".replace("_", " ").title() in context

    # The static "how to use this context" guidance is no longer rebuilt on
    # every call - it moved into the cached static system prompt instead.
    assert "HOW TO USE THIS STUDENT CONTEXT" not in context
    assert "<context_usage>" not in context


def test_context_usage_guidance_lives_in_static_system_prompt():
    """The static usage guidance (moved out of build_student_context) must be
    part of the cached COACH_AGENT_SYSTEM_PROMPT, not lost in the move."""
    assert "HOW TO USE THIS STUDENT CONTEXT" in prompts.COACH_AGENT_SYSTEM_PROMPT
    assert "<context_usage>" in prompts.COACH_AGENT_SYSTEM_PROMPT
    assert "</context_usage>" in prompts.COACH_AGENT_SYSTEM_PROMPT
    assert "<red_flag_recovery>" in prompts.COACH_AGENT_SYSTEM_PROMPT


def test_system_prompt_has_tool_call_discipline_guardrail():
    """Regression: the model must never narrate a logged/recorded/saved
    action without having actually just made that tool call this turn -
    this is the generic backstop for the record_review "says it logged but
    never calls the tool" bug, and must survive independently of any
    per-tool description wording."""
    assert "<tool_call_discipline>" in prompts.COACH_AGENT_SYSTEM_PROMPT
    assert "</tool_call_discipline>" in prompts.COACH_AGENT_SYSTEM_PROMPT
    lowered = prompts.COACH_AGENT_SYSTEM_PROMPT.lower()
    assert "never tell the student" in lowered
    assert "call the tool first" in lowered


def test_the_student_context_wins_over_the_dashboard():
    blocks = prompts.get_agent_system_blocks(
        dashboard_state={"profile": {"name": "Ignored"}},
        student_context="CUSTOM STUDENT CONTEXT",
    )
    assert blocks[-1]["text"] == "CUSTOM STUDENT CONTEXT"


def test_get_agent_system_blocks_returns_cache_tagged_static_and_dynamic_blocks():
    blocks = prompts.get_agent_system_blocks(
        dashboard_state=None, student_context="STUDENT DATA HERE"
    )

    assert len(blocks) == 2
    assert blocks[0] == {
        "type": "text",
        "text": prompts.COACH_AGENT_SYSTEM_PROMPT,
        "cache_control": {"type": "ephemeral"},
    }
    assert blocks[1]["type"] == "text"
    assert blocks[1]["text"] == "STUDENT DATA HERE"
    assert blocks[1]["cache_control"] == {"type": "ephemeral"}


def test_get_agent_system_blocks_falls_back_to_dashboard_state():
    blocks = prompts.get_agent_system_blocks(
        dashboard_state={
            "profile": {
                "name": "Bob",
                "quests_completed": 9,
                "member_since": "2026-03-15T09:00:00",
            },
            "current_quest": {"title": "Two Sum"},
            "alerts": [{"type": "review"}],
        },
        student_context=None,
    )

    assert len(blocks) == 2
    assert "CURRENT SESSION CONTEXT" in blocks[1]["text"]
    assert "User: Bob" in blocks[1]["text"]
    assert "Member Since: 2026-03-15" in blocks[1]["text"]
    assert "Current Quest: Two Sum" in blocks[1]["text"]
    assert blocks[1]["cache_control"] == {"type": "ephemeral"}


def test_get_agent_system_blocks_omits_dynamic_block_when_no_context():
    blocks = prompts.get_agent_system_blocks(dashboard_state=None, student_context=None)

    assert len(blocks) == 1
    assert blocks[0]["text"] == prompts.COACH_AGENT_SYSTEM_PROMPT
    assert blocks[0]["cache_control"] == {"type": "ephemeral"}


def test_format_activity_reads_db_get_weekly_activity_keys():
    """Regression: db.get_weekly_activity returns 'patterns'."""
    formatted = student_context_mod._format_activity(  # noqa: SLF001
        {
            "sessions": 3,
            "problems_solved": 5,
            "patterns": ["graphs", "sliding_window"],
        }
    )
    assert formatted == "Problems: 5 | Patterns: Graphs, Sliding Window"
