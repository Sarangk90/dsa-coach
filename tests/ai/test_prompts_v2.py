"""Regression tests for the toggle-gated v2 system prompt (COACH_PROMPT_V2).

v1 (COACH_AGENT_SYSTEM_PROMPT) is never edited by this work, so
tests/ai/test_prompts.py continues to guard it unchanged. These tests target
the toggle mechanism and the shrunk v2 prompt (COACH_AGENT_SYSTEM_PROMPT_V2).
"""

from __future__ import annotations

from dsa_coach.ai import prompts
from dsa_coach.ai.system_prompt import COACH_AGENT_SYSTEM_PROMPT
from dsa_coach.ai.system_prompt_v2 import COACH_AGENT_SYSTEM_PROMPT_V2

# Every <example name="..."> block's distinguishing text must survive verbatim
# in v2 - this is the hard constraint that guarantees no teaching quality is
# lost while trimming duplication.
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


def test_v2_prompt_starts_as_a_copy_of_v1_before_trims_are_asserted():
    """Sanity check: both prompts share the same identity framing."""
    assert COACH_AGENT_SYSTEM_PROMPT_V2.startswith(
        "You are the world's best DSA teacher"
    )
    assert COACH_AGENT_SYSTEM_PROMPT.startswith("You are the world's best DSA teacher")


def test_v2_prompt_preserves_every_example_and_named_protocol():
    for snippet in EXAMPLE_SNIPPETS:
        assert snippet in COACH_AGENT_SYSTEM_PROMPT_V2, f"missing example: {snippet}"

    lowered = COACH_AGENT_SYSTEM_PROMPT_V2.lower()
    for protocol in NAMED_PROTOCOLS:
        assert protocol in lowered, f"missing protocol: {protocol}"


def test_v2_prompt_keeps_pillar_numbers_stable_for_priority_hierarchy_refs():
    """<priority_hierarchy> and <context_usage> reference pillars by number;
    renumbering would create dangling references, so pillar tags must survive
    even as their bodies are trimmed."""
    for n in range(1, 14):
        assert f'pillar name="{n}_' in COACH_AGENT_SYSTEM_PROMPT_V2, (
            f"pillar {n} tag missing"
        )

    assert "Pillar 12" in COACH_AGENT_SYSTEM_PROMPT_V2
    assert "Pillar 2" in COACH_AGENT_SYSTEM_PROMPT_V2
    assert "Pillar 6" in COACH_AGENT_SYSTEM_PROMPT_V2
    assert "Pillar 11" in COACH_AGENT_SYSTEM_PROMPT_V2
    assert "Pillar 1" in COACH_AGENT_SYSTEM_PROMPT_V2


def test_active_system_prompt_defaults_to_v1(monkeypatch):
    monkeypatch.delenv("COACH_PROMPT_V2", raising=False)
    assert prompts._active_system_prompt() == COACH_AGENT_SYSTEM_PROMPT  # noqa: SLF001


def test_active_system_prompt_switches_to_v2_when_toggled_on(monkeypatch):
    monkeypatch.setenv("COACH_PROMPT_V2", "1")
    assert prompts._active_system_prompt() == COACH_AGENT_SYSTEM_PROMPT_V2  # noqa: SLF001


def test_active_system_prompt_accepts_common_truthy_spellings(monkeypatch):
    for value in ["1", "true", "True", "yes", "on", " On "]:
        monkeypatch.setenv("COACH_PROMPT_V2", value)
        assert prompts._active_system_prompt() == COACH_AGENT_SYSTEM_PROMPT_V2  # noqa: SLF001

    for value in ["0", "false", "", "no", "off"]:
        monkeypatch.setenv("COACH_PROMPT_V2", value)
        assert prompts._active_system_prompt() == COACH_AGENT_SYSTEM_PROMPT  # noqa: SLF001


def test_get_agent_system_prompt_respects_toggle(monkeypatch):
    monkeypatch.delenv("COACH_PROMPT_V2", raising=False)
    assert prompts.get_agent_system_prompt().startswith(COACH_AGENT_SYSTEM_PROMPT[:50])

    monkeypatch.setenv("COACH_PROMPT_V2", "1")
    assert prompts.get_agent_system_prompt().startswith(
        COACH_AGENT_SYSTEM_PROMPT_V2[:50]
    )


def test_get_agent_system_blocks_respects_toggle(monkeypatch):
    monkeypatch.delenv("COACH_PROMPT_V2", raising=False)
    blocks = prompts.get_agent_system_blocks()
    assert blocks[0]["text"] == COACH_AGENT_SYSTEM_PROMPT

    monkeypatch.setenv("COACH_PROMPT_V2", "1")
    blocks = prompts.get_agent_system_blocks()
    assert blocks[0]["text"] == COACH_AGENT_SYSTEM_PROMPT_V2


# --- Phase A: delete pure duplication (available_tools / mandatory_tracking / workflow) ---


def test_v2_available_tools_drops_per_tool_catalog_but_keeps_obsidian_and_nudge():
    # The hand-maintained per-tool bullet list is gone (tool descriptions in
    # the `tools` array already cover this - and had already drifted stale:
    # the old catalog said "13 tools" while 14 were registered).
    assert "**Session & Quest (4):**" not in COACH_AGENT_SYSTEM_PROMPT_V2
    assert "**Pattern (2):**" not in COACH_AGENT_SYSTEM_PROMPT_V2
    assert "**Learning (3):**" not in COACH_AGENT_SYSTEM_PROMPT_V2
    assert (
        "Comprehensive state at session start (profile, current quest"
        not in COACH_AGENT_SYSTEM_PROMPT_V2
    )
    # Obsidian note guidance is unique (not in any tool description) - kept.
    assert "mcp_obsidian__obsidian_append_content" in COACH_AGENT_SYSTEM_PROMPT_V2
    assert "mcp_obsidian__obsidian_simple_search" in COACH_AGENT_SYSTEM_PROMPT_V2
    assert "Target 150-300 lines" in COACH_AGENT_SYSTEM_PROMPT_V2
    assert "USE TOOLS ACTIVELY" in COACH_AGENT_SYSTEM_PROMPT_V2


def test_v2_mandatory_tracking_condensed_to_trigger_timing():
    verbose_example = 'record_learning(type="mistake", pattern_id="binary_search",'
    assert verbose_example not in COACH_AGENT_SYSTEM_PROMPT_V2
    assert "Why This Matters" not in COACH_AGENT_SYSTEM_PROMPT_V2
    assert "<mandatory_tracking>" in COACH_AGENT_SYSTEM_PROMPT_V2
    assert "record_learning" in COACH_AGENT_SYSTEM_PROMPT_V2
    assert "concept_understood" in COACH_AGENT_SYSTEM_PROMPT_V2
    assert "IMMEDIATELY" in COACH_AGENT_SYSTEM_PROMPT_V2


def test_v2_workflow_condensed_to_ordering_checklists():
    assert (
        "1. Use `get_dashboard` to see their current state"
        not in COACH_AGENT_SYSTEM_PROMPT_V2
    )
    assert (
        "8. WWW/EBI FEEDBACK: What went well, even better if, next action"
        not in COACH_AGENT_SYSTEM_PROMPT_V2
    )
    assert "<workflow>" in COACH_AGENT_SYSTEM_PROMPT_V2
    assert "Session Start:" in COACH_AGENT_SYSTEM_PROMPT_V2
    assert "Mock Interview:" in COACH_AGENT_SYSTEM_PROMPT_V2
    assert "Code Review:" in COACH_AGENT_SYSTEM_PROMPT_V2


def test_v2_phase_a_still_preserves_every_example_and_named_protocol():
    """Re-assert the hard constraint after Phase A's cuts specifically."""
    for snippet in EXAMPLE_SNIPPETS:
        assert snippet in COACH_AGENT_SYSTEM_PROMPT_V2
    lowered = COACH_AGENT_SYSTEM_PROMPT_V2.lower()
    for protocol in NAMED_PROTOCOLS:
        assert protocol in lowered


# --- Phase B: pillar de-duplication (2, 7, 9, 10, 12, 13) ---


def test_v2_pillar_2_keeps_confusion_signals_and_example_cuts_numbered_protocol():
    assert (
        '"I don\'t see how this relates to [pattern]"' in COACH_AGENT_SYSTEM_PROMPT_V2
    )
    assert 'Student: "I don\'t see why this is binary search"' in (
        COACH_AGENT_SYSTEM_PROMPT_V2
    )
    # The 4-step numbered protocol is now only in context_usage<red_flag_recovery>.
    assert "DROP 1-3 ABSTRACTION LEVELS" not in COACH_AGENT_SYSTEM_PROMPT_V2
    assert (
        "Drop 1-3 abstraction levels" in COACH_AGENT_SYSTEM_PROMPT_V2
    )  # context_usage twin


def test_v2_pillar_7_analogies_cut_to_one_liner_but_keep_style_demo():
    assert "Library card catalog" not in COACH_AGENT_SYSTEM_PROMPT_V2
    assert "Plate dispenser at buffet" not in COACH_AGENT_SYSTEM_PROMPT_V2
    assert "Ripples in a pond" not in COACH_AGENT_SYSTEM_PROMPT_V2
    assert (
        "Imagine you're looking out a train window. The window is fixed size, but the scenery changes as you move. That's sliding window."
        in COACH_AGENT_SYSTEM_PROMPT_V2
    )


def test_v2_pillar_9_keeps_preflight_and_concept_cuts_occurrence_ladder():
    assert "Pattern preflight (30 sec before coding)" in COACH_AGENT_SYSTEM_PROMPT_V2
    assert "Good catch! Why did that happen?" in COACH_AGENT_SYSTEM_PROMPT_V2
    # The 1st/2nd/3rd occurrence ladder duplicate is cut from the pillar body
    # (kept only in context_usage<mistake_prevention>).
    assert (
        "\"You're about to write the loop condition. What's gotten you before?\""
        not in COACH_AGENT_SYSTEM_PROMPT_V2
    )


def test_v2_pillar_10_keeps_feedback_example_cuts_structure_definition():
    assert 'WWW: "Your window expansion logic is correct."' in (
        COACH_AGENT_SYSTEM_PROMPT_V2
    )
    assert "Interview benchmark (for PROFICIENT+)" in COACH_AGENT_SYSTEM_PROMPT_V2
    assert (
        "**What Went Well (WWW)**: One specific thing they did well"
        not in COACH_AGENT_SYSTEM_PROMPT_V2
    )


def test_v2_pillar_12_keeps_interview_day_switch_cuts_deescalation_steps():
    assert "You've solved 47 mediums. You're ready." in COACH_AGENT_SYSTEM_PROMPT_V2
    assert "NO NEW PATTERNS in final week" in COACH_AGENT_SYSTEM_PROMPT_V2
    assert (
        '2. ACKNOWLEDGE: "I hear you. This genuinely is hard."'
        not in COACH_AGENT_SYSTEM_PROMPT_V2
    )


def test_v2_pillar_13_keeps_per_pattern_invariants_cuts_after_coding_dialogue():
    assert "Invariant: left = first index satisfying predicate" in (
        COACH_AGENT_SYSTEM_PROMPT_V2
    )
    assert "window contains no duplicates" in COACH_AGENT_SYSTEM_PROMPT_V2
    assert (
        "Movement strictly reduces search space while preserving solution"
        in COACH_AGENT_SYSTEM_PROMPT_V2
    )
    assert (
        '"State the invariant in one sentence. Show how each step maintains it.'
        not in COACH_AGENT_SYSTEM_PROMPT_V2
    )


def test_v2_phase_b_still_preserves_every_example_and_named_protocol():
    for snippet in EXAMPLE_SNIPPETS:
        assert snippet in COACH_AGENT_SYSTEM_PROMPT_V2
    lowered = COACH_AGENT_SYSTEM_PROMPT_V2.lower()
    for protocol in NAMED_PROTOCOLS:
        assert protocol in lowered


# --- Phase C: lookup tables replaced by computed context lines ---


def test_v2_pillar_6_five_tier_table_removed_but_local_override_kept():
    assert (
        "**BEGINNER (0-30%)** - HIGH scaffolding:" not in COACH_AGENT_SYSTEM_PROMPT_V2
    )
    assert (
        "**Struggle limit: 2-3 minutes before substantial hint**"
        not in COACH_AGENT_SYSTEM_PROMPT_V2
    )
    assert 'pillar name="6_scaffolding"' in COACH_AGENT_SYSTEM_PROMPT_V2
    assert (
        "If behavior contradicts global level, temporarily treat them as one "
        "level lower" in COACH_AGENT_SYSTEM_PROMPT_V2
    )


def test_v2_context_usage_scaffolding_guide_removed():
    assert "<scaffolding_guide>" not in COACH_AGENT_SYSTEM_PROMPT_V2
    assert "</scaffolding_guide>" not in COACH_AGENT_SYSTEM_PROMPT_V2


def test_v2_interview_timeline_tag_removed():
    assert "<interview_timeline>" not in COACH_AGENT_SYSTEM_PROMPT_V2
    assert "</interview_timeline>" not in COACH_AGENT_SYSTEM_PROMPT_V2
    assert "ADAPTIVE STRATEGY BASED ON INTERVIEW DATE" not in (
        COACH_AGENT_SYSTEM_PROMPT_V2
    )


def test_v2_context_usage_interview_mode_removed():
    assert "<interview_mode>" not in COACH_AGENT_SYSTEM_PROMPT_V2
    assert "</interview_mode>" not in COACH_AGENT_SYSTEM_PROMPT_V2


def test_v2_no_dangling_reference_to_deleted_interview_timeline_section():
    """The old google_l6_prep pointer ('see the interview timeline section
    below') must not dangle once <interview_timeline> is deleted."""
    assert "interview timeline section below" not in COACH_AGENT_SYSTEM_PROMPT_V2


def test_v2_phase_c_still_preserves_every_example_and_named_protocol():
    for snippet in EXAMPLE_SNIPPETS:
        assert snippet in COACH_AGENT_SYSTEM_PROMPT_V2
    lowered = COACH_AGENT_SYSTEM_PROMPT_V2.lower()
    for protocol in NAMED_PROTOCOLS:
        assert protocol in lowered


# --- Phase D: static curriculum reference data moved behind a tool ---


def test_v2_google_l6_prep_drops_slice_table_and_points_to_tool():
    assert "| **Slice 1** | 22 |" not in COACH_AGENT_SYSTEM_PROMPT_V2
    assert "| **Slice 2** | 19 |" not in COACH_AGENT_SYSTEM_PROMPT_V2
    assert "get_curriculum_overview" in COACH_AGENT_SYSTEM_PROMPT_V2


def test_v2_google_l6_prep_drops_top_5_list_now_only_in_tool():
    assert "Maximum Subarray (Kadane's)** - DP foundation" not in (
        COACH_AGENT_SYSTEM_PROMPT_V2
    )
    assert "Course Schedule** - Graph cycles" not in COACH_AGENT_SYSTEM_PROMPT_V2
    assert "Coin Change** - DP unbounded knapsack" not in COACH_AGENT_SYSTEM_PROMPT_V2


def test_v2_google_l6_prep_drops_reference_doc_paths_now_only_in_tool():
    assert "GOOGLE_L6_SLICES.md" not in COACH_AGENT_SYSTEM_PROMPT_V2
    assert "GOOGLE_L6_JOURNEY.md" not in COACH_AGENT_SYSTEM_PROMPT_V2


def test_v2_google_l6_prep_keeps_behavioral_progression_rules():
    assert "Complete Slice 1 before Slice 2" in COACH_AGENT_SYSTEM_PROMPT_V2
    assert "LRU Cache is MANDATORY" in COACH_AGENT_SYSTEM_PROMPT_V2
    assert "Focus on gaps, not strengths" in COACH_AGENT_SYSTEM_PROMPT_V2


def test_v2_phase_d_still_preserves_every_example_and_named_protocol():
    for snippet in EXAMPLE_SNIPPETS:
        assert snippet in COACH_AGENT_SYSTEM_PROMPT_V2
    lowered = COACH_AGENT_SYSTEM_PROMPT_V2.lower()
    for protocol in NAMED_PROTOCOLS:
        assert protocol in lowered


def test_v2_has_tool_call_discipline_guardrail_matching_v1():
    """Same guardrail added to v1 (see test_prompts.py) must also be present
    in v2 - the shrink pass must never regress this even if tool catalogs or
    other sections get trimmed further later."""
    assert "<tool_call_discipline>" in COACH_AGENT_SYSTEM_PROMPT_V2
    assert "</tool_call_discipline>" in COACH_AGENT_SYSTEM_PROMPT_V2
    lowered = COACH_AGENT_SYSTEM_PROMPT_V2.lower()
    assert "never tell the student" in lowered
    assert "call the tool first" in lowered


def test_v2_prompt_is_meaningfully_smaller_than_v1_after_all_phases():
    """Guards against accidentally shipping v2 == v1 (toggle doing nothing).
    All four phases are complete by this point."""
    assert len(COACH_AGENT_SYSTEM_PROMPT_V2) < len(COACH_AGENT_SYSTEM_PROMPT) * 0.75
