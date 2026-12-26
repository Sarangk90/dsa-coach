"""TDD tests for the modular coaching skills engine (Milestone 3)."""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

import pytest

from dsa_coach.agent.sdk_agent import SDKCoachAgent
from dsa_coach.agent.workflows import SessionMode
from dsa_coach.ai.prompts import get_agent_system_blocks
from dsa_coach.ai.skill_router import (
    ALL_SKILL_NAMES,
    compose_active_skills,
    load_core_prompt,
    load_skill,
    select_skills,
)
from dsa_coach.ai.student_context import (
    _compute_return_guidance,
    _compute_time_budget_line,
)
from dsa_coach.storage.db import Database


def test_core_prompt_is_lean_and_free_of_legacy_clutter():
    core = load_core_prompt()
    assert core.startswith("You are the world's best DSA teacher")
    assert "<tool_call_discipline>" in core
    assert "<learning_evidence>" in core
    assert "obsidian" not in core.lower()
    assert "system design" not in core.lower()
    # Core prompt stays compact (~<= 8,000 chars vs legacy ~23,000 char monolith).
    assert len(core) < 8_500


def test_all_declared_skill_files_load_and_are_non_empty():
    assert set(ALL_SKILL_NAMES) == {
        "learn_pattern",
        "relearning",
        "guided_practice",
        "blind_review",
        "sprint_15m",
        "mock_interview",
        "code_review",
        "stuck_recovery",
    }
    for name in ALL_SKILL_NAMES:
        text = load_skill(name)
        assert len(text.strip()) > 150
        assert "obsidian" not in text.lower()
        assert "system design" not in text.lower()


def test_select_skills_routes_deterministically_by_mode_budget_and_friction():
    # Learning a new pattern with friction -> learn_pattern + stuck_recovery
    assert select_skills(
        mode=SessionMode.LEARNING,
        blind_mode=False,
        time_budget_mins=45,
        has_friction=True,
    ) == ["learn_pattern", "stuck_recovery"]

    # 15-minute Blind Review sprint -> blind_review + sprint_15m
    assert select_skills(
        mode=SessionMode.REVIEWING,
        blind_mode=True,
        time_budget_mins=15,
        has_friction=False,
    ) == ["blind_review", "sprint_15m"]

    # Deep practice -> guided_practice + code_review
    assert select_skills(
        mode=SessionMode.PRACTICING,
        blind_mode=False,
        time_budget_mins=45,
        has_friction=False,
    ) == ["guided_practice", "code_review"]

    # Mock interview -> mock_interview (no stuck_recovery coddling)
    assert select_skills(
        mode=SessionMode.SIMULATING,
        blind_mode=True,
        time_budget_mins=45,
        has_friction=True,
    ) == ["mock_interview"]


def test_compose_active_skills_and_system_blocks_preserve_prompt_cache_split():
    skills_block = compose_active_skills(["blind_review", "sprint_15m"])
    assert "blind_review" in skills_block
    assert "sprint_15m" in skills_block
    assert (
        "Ladder Method" not in skills_block
    )  # Learning skill NOT bloated into review!

    blocks = get_agent_system_blocks(
        student_context="Today: 2026-12-12",
        active_skills=["blind_review", "sprint_15m"],
    )
    # Block 1 = static cached Core Persona; Block 2 = active skills + dynamic context.
    assert len(blocks) == 2
    assert blocks[0]["cache_control"] == {"type": "ephemeral"}
    assert "You are the world's best DSA teacher" in blocks[0]["text"]
    assert "sprint_15m" not in blocks[0]["text"]
    assert "sprint_15m" in blocks[1]["text"]
    assert "Today: 2026-12-12" in blocks[1]["text"]


def test_working_pro_return_guidance_and_time_budget_lines():
    today = date(2026, 12, 12)
    assert _compute_return_guidance(today, today=today) is None
    assert _compute_return_guidance(today - timedelta(days=1), today=today) is None

    gap_line = _compute_return_guidance(today - timedelta(days=5), today=today)
    assert gap_line is not None
    assert not any(char.isdigit() for char in gap_line)
    assert "guilt" in gap_line.lower() or "welcome" in gap_line.lower()

    sprint_line = _compute_time_budget_line(15)
    assert sprint_line is not None
    assert "15" in sprint_line
    assert "sprint" in sprint_line.lower()
    deep_line = _compute_time_budget_line(45)
    assert deep_line is not None
    assert "45" in deep_line


@pytest.mark.asyncio
async def test_sdk_agent_scopes_tools_to_active_workflow_mode(tmp_path: Path):
    """SDKCoachAgent.get_tools_for_llm() enforces WorkflowManager mode tool gating."""
    async with Database(tmp_path / "mode_tools.db") as db:
        agent = SDKCoachAgent(db=db, allow_browser=False)
        await agent.initialize()

        await agent.set_mode(SessionMode.SIMULATING, blind_mode=True)
        sim_tool_names = {t["name"] for t in agent.get_tools_for_llm()}
        assert "complete_quest" in sim_tool_names
        assert "diagnose_understanding" not in sim_tool_names

        await agent.set_mode(SessionMode.LEARNING, pattern_id="sliding_window")
        learn_tool_names = {t["name"] for t in agent.get_tools_for_llm()}
        assert "diagnose_understanding" in learn_tool_names
        assert "show_visual_trace" in learn_tool_names


def test_teaching_priority_and_request_scope():
    from dsa_coach.ai.client import LLMConfig, teaching_config

    assert select_skills(
        relearning=True, user_message="Code and key idea", has_friction=True
    ) == ["relearning"]
    assert select_skills(relearning=True, user_message="Review my current Python") == [
        "relearning",
        "code_review",
    ]
    assert "relearning" not in select_skills(
        relearning=True, blind_mode=True, mode=SessionMode.REVIEWING
    )
    assert select_skills(relearning=True, mode=SessionMode.SIMULATING) == [
        "mock_interview"
    ]
    cfg = LLMConfig(
        provider="openai", model="gpt-6-sol", openai_reasoning_effort="none"
    )
    assert teaching_config(cfg).openai_reasoning_effort == "low"
    assert cfg.openai_reasoning_effort == "none"
    for effort in ("off", "high"):
        cfg.openai_reasoning_effort = effort
        assert teaching_config(cfg).openai_reasoning_effort == effort
    cfg = LLMConfig(provider="anthropic", thinking_budget=0)
    assert teaching_config(cfg).thinking_budget == 0


@pytest.mark.parametrize(
    "message",
    [
        "Can I use quicksort?",
        "What is the shortest path?",
        "How do fast and slow pointers detect a cycle?",
        "Should I use quick select here?",
        "Does Python short circuit the and operator?",
        "How fast is binary search?",
        "I am not ready for a mock interview",
        "Don't mock me",
        "Mock interview is not what I want",
        "Mock interview? No thanks.",
        "Explain 'mock interview'",
    ],
)
def test_mentions_do_not_change_the_session(message):
    assert select_skills(user_message=message) == ["guided_practice"]


@pytest.mark.parametrize(
    "message",
    [
        "Let's do a quick review",
        "Give me a brief refresher",
        "Keep it short please",
        "I'm in a hurry today",
        "15m warmup before standup",
    ],
)
def test_explicit_quick_requests_enable_sprint(message):
    assert "sprint_15m" in select_skills(user_message=message)
