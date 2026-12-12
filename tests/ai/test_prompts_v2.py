"""Regression tests for the modular coaching prompt & skill library.

Guards that every key pedagogical example, named protocol, and tool-call
discipline guardrail survives cleanly across `core.md` + `skills/*.md`
with zero legacy Obsidian or System Design clutter.
"""

from __future__ import annotations

from dsa_coach.ai.skill_router import ALL_SKILL_NAMES, load_core_prompt, load_skill
from dsa_coach.ai.system_prompt import COACH_AGENT_SYSTEM_PROMPT

ALL_SKILLS_COMBINED = "\n\n".join(
    [load_core_prompt(), *[load_skill(name) for name in ALL_SKILL_NAMES]]
)


def test_core_prompt_keeps_identity_and_critical_guardrails():
    assert COACH_AGENT_SYSTEM_PROMPT.startswith("You are the world's best DSA teacher")
    assert "<priority_hierarchy>" in COACH_AGENT_SYSTEM_PROMPT
    assert "<tool_call_discipline>" in COACH_AGENT_SYSTEM_PROMPT
    assert "<quest_integrity>" in COACH_AGENT_SYSTEM_PROMPT
    assert "get_curriculum_overview" in COACH_AGENT_SYSTEM_PROMPT
    lowered = COACH_AGENT_SYSTEM_PROMPT.lower()
    assert "never tell the student" in lowered
    assert "call the tool first" in lowered
    assert "obsidian" not in lowered
    assert "system design" not in lowered


def test_skill_library_preserves_every_named_protocol_and_example():
    lowered = ALL_SKILLS_COMBINED.lower()
    for protocol in (
        "ladder method",
        "dive",
        "www",
        "ebi",
        "feynman",
        "pattern preflight",
        "recovery",
        "dsviz",
        "mermaid",
        "show_visual_trace",
    ):
        assert protocol in lowered, f"missing protocol: {protocol}"

    assert 'Teaching "Koko Eating Bananas" (Binary Search on Answer):' in load_skill(
        "learn_pattern"
    )
    assert "train window" in load_skill("learn_pattern").lower()
    assert "forget the algorithm name" in load_skill("stuck_recovery").lower()
    assert "Even better if" in load_skill("code_review")
    assert "15-minute" in load_skill("sprint_15m").lower()
