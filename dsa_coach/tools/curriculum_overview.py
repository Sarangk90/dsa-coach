"""Static Google L6 curriculum overview tool (1): get_curriculum_overview.

Moves reference data that used to live inline in the prompt's
<google_l6_prep> block (slice counts, top-5 must-know problems, reference
doc paths) behind an on-demand tool call for the v2 prompt. v1 keeps this
data inline in the static prompt; v2 fetches it here instead.

Slice counts are derived from quests.json's own tags rather than
hand-typed, so they can't silently drift the way the prompt's old
hardcoded 22/19/13 table could.
"""

from __future__ import annotations

from ..curriculum import get_curriculum_data
from ..storage.db import Database
from .registry import ToolResult, tool

_TOP_5_MUST_KNOW_COLD = [
    {"problem": "LRU Cache", "why": "THE most asked design problem"},
    {"problem": "Maximum Subarray (Kadane's)", "why": "DP foundation"},
    {"problem": "Course Schedule", "why": "Graph cycles, topo sort"},
    {"problem": "Binary Tree Max Path Sum", "why": "Tree DP, Google favorite"},
    {"problem": "Coin Change", "why": "DP unbounded knapsack"},
]

_REFERENCE_DOCS = [
    {
        "file": "GOOGLE_L6_SLICES.md",
        "contains": "Complete problem lists per slice, timeline estimates",
    },
    {
        "file": "GOOGLE_L6_JOURNEY.md",
        "contains": "Learning path, dependency graph, study schedule",
    },
]

_SLICE_READINESS = {
    "slice-1": "70%",
    "slice-2": "85%",
    "slice-3": "93%",
}

_SLICE_GOALS = {
    "slice-1": "Foundation - DP, advanced graphs, trees",
    "slice-2": "Depth - Backtracking, heaps, linked lists",
    "slice-3": "Mastery - Hard DP, intervals, trie",
}


def _compute_slice_counts() -> dict[str, int]:
    """Count problems tagged per slice directly from quests.json.

    Extracts only the `tags` field per problem (never the wholesale
    curriculum structure), per the repo rule against sending quests.json
    wholesale to the model.
    """
    data = get_curriculum_data()
    counts = {"slice-1": 0, "slice-2": 0, "slice-3": 0}
    for pattern in data.get("curriculum", {}).get("fast_track", []):
        for concept in pattern.get("concepts", []):
            for problem in concept.get("practice_problems", []):
                for tag in problem.get("tags", []):
                    if tag in counts:
                        counts[tag] += 1
    return counts


@tool(
    name="get_curriculum_overview",
    description=(
        "Static Google L6 curriculum overview: slice table (problem counts + "
        "interview-readiness %), top-5 must-know-cold problems, and reference "
        "doc paths. Fetch when picking next problems, celebrating a completed "
        "slice, or discussing the overall curriculum - don't guess these numbers."
    ),
    category="consolidated",
)
async def get_curriculum_overview(db: Database, user_id: str = "default") -> ToolResult:
    """Return curated slice counts, top-5 problems, and reference docs.

    Purely static/curated data - no per-user query needed, but db/user_id
    are accepted for registry-injection consistency with other tools.
    """
    counts = _compute_slice_counts()
    slices = [
        {
            "slice": slice_tag,
            "problem_count": counts[slice_tag],
            "interview_readiness": _SLICE_READINESS[slice_tag],
            "goal": _SLICE_GOALS[slice_tag],
        }
        for slice_tag in ("slice-1", "slice-2", "slice-3")
    ]

    return ToolResult(
        success=True,
        data={
            "progression_rules": [
                "Complete Slice 1 before Slice 2 - it builds the DP foundation",
                "Focus on gaps, not strengths",
                "Critical path: Recursion -> DP",
                "LRU Cache is MANDATORY - must be cold-perfect before any interview",
            ],
            "slices": slices,
            "top_5_must_know_cold": _TOP_5_MUST_KNOW_COLD,
            "reference_docs": _REFERENCE_DOCS,
        },
    )
