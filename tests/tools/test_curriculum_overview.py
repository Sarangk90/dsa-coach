"""Tests for the get_curriculum_overview tool (Phase D: static curriculum
reference data moved behind a tool, fetched on demand instead of living in
the prompt).

Slice counts are cross-checked against quests.json's own tags rather than
hardcoded, so this test can't silently pass if the tool's counts drift from
the real curriculum data.
"""

from __future__ import annotations

from dsa_coach.curriculum import get_curriculum_data
from dsa_coach.tools.consolidated import get_curriculum_overview
from dsa_coach.tools.registry import _TOOL_REGISTRY


def _expected_slice_counts() -> dict[str, int]:
    data = get_curriculum_data()
    counts = {"slice-1": 0, "slice-2": 0, "slice-3": 0}
    for pattern in data.get("curriculum", {}).get("fast_track", []):
        for concept in pattern.get("concepts", []):
            for problem in concept.get("practice_problems", []):
                for tag in problem.get("tags", []):
                    if tag in counts:
                        counts[tag] += 1
    return counts


async def test_get_curriculum_overview_returns_slice_counts_matching_quests_json():
    result = await get_curriculum_overview(db=None, user_id="default")
    assert result.success

    expected = _expected_slice_counts()
    slices_by_tag = {s["slice"]: s for s in result.data["slices"]}

    for slice_tag, expected_count in expected.items():
        assert slices_by_tag[slice_tag]["problem_count"] == expected_count
        assert "interview_readiness" in slices_by_tag[slice_tag]


async def test_get_curriculum_overview_returns_top_5_and_reference_docs():
    result = await get_curriculum_overview(db=None, user_id="default")

    assert len(result.data["top_5_must_know_cold"]) == 5
    problems = {item["problem"] for item in result.data["top_5_must_know_cold"]}
    assert "LRU Cache" in problems

    ref_files = {doc["file"] for doc in result.data["reference_docs"]}
    assert "GOOGLE_L6_SLICES.md" in ref_files
    assert "GOOGLE_L6_JOURNEY.md" in ref_files


async def test_get_curriculum_overview_includes_progression_rules():
    result = await get_curriculum_overview(db=None, user_id="default")
    rules_text = " ".join(result.data["progression_rules"])
    assert "LRU Cache" in rules_text
    assert "Slice 1" in rules_text


async def test_get_curriculum_overview_never_echoes_raw_quests_json():
    result = await get_curriculum_overview(db=None, user_id="default")
    serialized_keys = set(result.data.keys())
    # Never leak the wholesale curriculum structure (e.g. "curriculum" key
    # or a "fast_track" list of full pattern dicts) - only curated fields.
    assert "curriculum" not in serialized_keys
    assert "fast_track" not in serialized_keys
    assert "concepts" not in serialized_keys


def test_get_curriculum_overview_is_registered_as_consolidated_tool():
    registered = _TOOL_REGISTRY.get("get_curriculum_overview")
    assert registered is not None
    assert registered.category == "consolidated"
