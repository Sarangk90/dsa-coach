"""Regression tests for the canonical shrunk system prompt (formerly v2).

Guards that every <example> block, named protocol, pillar number, and
tool-call discipline guardrail survives while duplication stays removed.
"""

from __future__ import annotations

from dsa_coach.ai.system_prompt import COACH_AGENT_SYSTEM_PROMPT

# Every <example name="..."> block's distinguishing text must survive verbatim.
EXAMPLE_SNIPPETS = [
    'Teaching "Koko Eating Bananas" (Binary Search on Answer):',  # koko_bananas
    "You: \"Fair. Let's forget the algorithm name. Here's [3,6,9]...\"",  # recovery
    'EBI: "Even better if you updated the sum in O(1) instead of recalculating."',  # feedback
]

# Named protocols that must remain discoverable (case-insensitive substring).
NAMED_PROTOCOLS = [
    "ladder method",
    "dive",
    "www/ebi",
    "feynman",
    "pattern preflight",
    "recovery",
]


def test_prompt_keeps_identity_framing():
    assert COACH_AGENT_SYSTEM_PROMPT.startswith("You are the world's best DSA teacher")


def test_prompt_preserves_every_example_and_named_protocol():
    for snippet in EXAMPLE_SNIPPETS:
        assert snippet in COACH_AGENT_SYSTEM_PROMPT, f"missing example: {snippet}"

    lowered = COACH_AGENT_SYSTEM_PROMPT.lower()
    for protocol in NAMED_PROTOCOLS:
        assert protocol in lowered, f"missing protocol: {protocol}"


def test_prompt_keeps_pillar_numbers_stable_for_priority_hierarchy_refs():
    """<priority_hierarchy> and <context_usage> reference pillars by number;
    renumbering would create dangling references, so pillar tags must survive."""
    for n in range(1, 14):
        assert f'pillar name="{n}_' in COACH_AGENT_SYSTEM_PROMPT, (
            f"pillar {n} tag missing"
        )

    assert "Pillar 12" in COACH_AGENT_SYSTEM_PROMPT
    assert "Pillar 2" in COACH_AGENT_SYSTEM_PROMPT
    assert "Pillar 6" in COACH_AGENT_SYSTEM_PROMPT
    assert "Pillar 11" in COACH_AGENT_SYSTEM_PROMPT
    assert "Pillar 1" in COACH_AGENT_SYSTEM_PROMPT


# --- Phase A: pure duplication removed (available_tools / mandatory_tracking / workflow) ---


def test_available_tools_drops_per_tool_catalog_but_keeps_obsidian_and_nudge():
    assert "**Session & Quest (4):**" not in COACH_AGENT_SYSTEM_PROMPT
    assert "**Pattern (2):**" not in COACH_AGENT_SYSTEM_PROMPT
    assert "**Learning (3):**" not in COACH_AGENT_SYSTEM_PROMPT
    assert (
        "Comprehensive state at session start (profile, current quest"
        not in COACH_AGENT_SYSTEM_PROMPT
    )
    assert "mcp_obsidian__obsidian_append_content" in COACH_AGENT_SYSTEM_PROMPT
    assert "mcp_obsidian__obsidian_simple_search" in COACH_AGENT_SYSTEM_PROMPT
    assert "Target 150-300 lines" in COACH_AGENT_SYSTEM_PROMPT
    assert "USE TOOLS ACTIVELY" in COACH_AGENT_SYSTEM_PROMPT


def test_mandatory_tracking_condensed_to_trigger_timing():
    verbose_example = 'record_learning(type="mistake", pattern_id="binary_search",'
    assert verbose_example not in COACH_AGENT_SYSTEM_PROMPT
    assert "Why This Matters" not in COACH_AGENT_SYSTEM_PROMPT
    assert "<mandatory_tracking>" in COACH_AGENT_SYSTEM_PROMPT
    assert "record_learning" in COACH_AGENT_SYSTEM_PROMPT
    assert "concept_understood" in COACH_AGENT_SYSTEM_PROMPT
    assert "IMMEDIATELY" in COACH_AGENT_SYSTEM_PROMPT


def test_workflow_condensed_to_ordering_checklists():
    assert (
        "1. Use `get_dashboard` to see their current state"
        not in COACH_AGENT_SYSTEM_PROMPT
    )
    assert (
        "8. WWW/EBI FEEDBACK: What went well, even better if, next action"
        not in COACH_AGENT_SYSTEM_PROMPT
    )
    assert "<workflow>" in COACH_AGENT_SYSTEM_PROMPT
    assert "Session Start:" in COACH_AGENT_SYSTEM_PROMPT
    assert "Mock Interview:" in COACH_AGENT_SYSTEM_PROMPT
    assert "Code Review:" in COACH_AGENT_SYSTEM_PROMPT


# --- Phase B: pillar de-duplication (2, 7, 9, 10, 12, 13) ---


def test_pillar_2_keeps_confusion_signals_and_example_cuts_numbered_protocol():
    assert '"I don\'t see how this relates to [pattern]"' in COACH_AGENT_SYSTEM_PROMPT
    assert 'Student: "I don\'t see why this is binary search"' in (
        COACH_AGENT_SYSTEM_PROMPT
    )
    assert "DROP 1-3 ABSTRACTION LEVELS" not in COACH_AGENT_SYSTEM_PROMPT
    assert "Drop 1-3 abstraction levels" in COACH_AGENT_SYSTEM_PROMPT


def test_pillar_7_analogies_cut_to_one_liner_but_keep_style_demo():
    assert "Library card catalog" not in COACH_AGENT_SYSTEM_PROMPT
    assert "Plate dispenser at buffet" not in COACH_AGENT_SYSTEM_PROMPT
    assert "Ripples in a pond" not in COACH_AGENT_SYSTEM_PROMPT
    assert (
        "Imagine you're looking out a train window. The window is fixed size, but the scenery changes as you move. That's sliding window."
        in COACH_AGENT_SYSTEM_PROMPT
    )


def test_pillar_9_keeps_preflight_and_concept_cuts_occurrence_ladder():
    assert "Pattern preflight (30 sec before coding)" in COACH_AGENT_SYSTEM_PROMPT
    assert "Good catch! Why did that happen?" in COACH_AGENT_SYSTEM_PROMPT
    assert (
        "\"You're about to write the loop condition. What's gotten you before?\""
        not in COACH_AGENT_SYSTEM_PROMPT
    )


def test_pillar_10_keeps_feedback_example_cuts_structure_definition():
    assert 'WWW: "Your window expansion logic is correct."' in COACH_AGENT_SYSTEM_PROMPT
    assert "Interview benchmark (for PROFICIENT+)" in COACH_AGENT_SYSTEM_PROMPT
    assert (
        "**What Went Well (WWW)**: One specific thing they did well"
        not in COACH_AGENT_SYSTEM_PROMPT
    )


def test_pillar_12_keeps_interview_day_switch_cuts_deescalation_steps():
    assert "You've solved 47 mediums. You're ready." in COACH_AGENT_SYSTEM_PROMPT
    assert "NO NEW PATTERNS in final week" in COACH_AGENT_SYSTEM_PROMPT
    assert (
        '2. ACKNOWLEDGE: "I hear you. This genuinely is hard."'
        not in COACH_AGENT_SYSTEM_PROMPT
    )


def test_pillar_13_keeps_per_pattern_invariants_cuts_after_coding_dialogue():
    assert "Invariant: left = first index satisfying predicate" in (
        COACH_AGENT_SYSTEM_PROMPT
    )
    assert "window contains no duplicates" in COACH_AGENT_SYSTEM_PROMPT
    assert (
        "Movement strictly reduces search space while preserving solution"
        in COACH_AGENT_SYSTEM_PROMPT
    )
    assert (
        '"State the invariant in one sentence. Show how each step maintains it.'
        not in COACH_AGENT_SYSTEM_PROMPT
    )


# --- Phase C: lookup tables replaced by computed context lines ---


def test_pillar_6_five_tier_table_removed_but_local_override_kept():
    assert "**BEGINNER (0-30%)** - HIGH scaffolding:" not in COACH_AGENT_SYSTEM_PROMPT
    assert (
        "**Struggle limit: 2-3 minutes before substantial hint**"
        not in COACH_AGENT_SYSTEM_PROMPT
    )
    assert 'pillar name="6_scaffolding"' in COACH_AGENT_SYSTEM_PROMPT
    assert (
        "If behavior contradicts global level, temporarily treat them as one "
        "level lower" in COACH_AGENT_SYSTEM_PROMPT
    )


def test_context_usage_scaffolding_guide_and_interview_timeline_removed():
    assert "<scaffolding_guide>" not in COACH_AGENT_SYSTEM_PROMPT
    assert "<interview_timeline>" not in COACH_AGENT_SYSTEM_PROMPT
    assert "<interview_mode>" not in COACH_AGENT_SYSTEM_PROMPT
    assert "interview timeline section below" not in COACH_AGENT_SYSTEM_PROMPT


# --- Phase D: static curriculum reference data moved behind a tool ---


def test_google_l6_prep_points_to_tool_and_keeps_behavioral_rules():
    assert "| **Slice 1** | 22 |" not in COACH_AGENT_SYSTEM_PROMPT
    assert "| **Slice 2** | 19 |" not in COACH_AGENT_SYSTEM_PROMPT
    assert "get_curriculum_overview" in COACH_AGENT_SYSTEM_PROMPT
    assert "Maximum Subarray (Kadane's)** - DP foundation" not in (
        COACH_AGENT_SYSTEM_PROMPT
    )
    assert "GOOGLE_L6_SLICES.md" not in COACH_AGENT_SYSTEM_PROMPT
    assert "Complete Slice 1 before Slice 2" in COACH_AGENT_SYSTEM_PROMPT
    assert "LRU Cache is MANDATORY" in COACH_AGENT_SYSTEM_PROMPT
    assert "Focus on gaps, not strengths" in COACH_AGENT_SYSTEM_PROMPT


def test_tool_call_discipline_guardrail_present():
    assert "<tool_call_discipline>" in COACH_AGENT_SYSTEM_PROMPT
    assert "</tool_call_discipline>" in COACH_AGENT_SYSTEM_PROMPT
    lowered = COACH_AGENT_SYSTEM_PROMPT.lower()
    assert "never tell the student" in lowered
    assert "call the tool first" in lowered
