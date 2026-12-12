"""Zero-LLM 3-minute Pattern Recognition Drill generator backed by quests.json.

Combines curated high-craft constraint scenarios with dynamically synthesized
curriculum cards across all patterns, sanitizing any pattern-name leaks so
learners train genuine blind pattern recognition.
"""

from __future__ import annotations

import random
import re
from typing import Any

from dsa_coach.curriculum import load_all_problems

_CURATED_DRILL_BANK: list[dict[str, Any]] = [
    {
        "quest_id": "sliding_window_minimum_window_substring",
        "title": "Shortest Covering Substring",
        "prompt_snippet": (
            "Given two strings s and t, find the shortest contiguous substring of s "
            "that contains every character of t with at least its required frequency."
        ),
        "constraints": "1 <= len(s), len(t) <= 10^5 · Target O(n)",
        "correct_pattern_id": "sliding_window",
        "signal_explanation": (
            "Contiguous substring + O(n) + monotonic validity condition (adding characters "
            "only helps satisfy counts; shrinking from left tightens the answer) is classic Sliding Window."
        ),
    },
    {
        "quest_id": "binary_search_rotated_sorted_array",
        "title": "Search in Shifted Monotonic Sequence",
        "prompt_snippet": (
            "A strictly increasing array of unique integers was rotated at an unknown pivot. "
            "Locate a target value's index or return -1."
        ),
        "constraints": "1 <= n <= 10^5 · Required O(log n)",
        "correct_pattern_id": "binary_search",
        "signal_explanation": (
            "O(log n) lookup + at least one half around mid is guaranteed sorted lets you "
            "discard half the search space each iteration (Binary Search)."
        ),
    },
    {
        "quest_id": "graphs_course_schedule",
        "title": "Feasible Dependency Ordering",
        "prompt_snippet": (
            "There are n tasks labeled 0..n-1 and directed prerequisite pairs [a, b] meaning "
            "b must finish before a. Determine whether all tasks can be completed."
        ),
        "constraints": "1 <= n <= 2000 · Directed dependencies",
        "correct_pattern_id": "graphs",
        "signal_explanation": (
            "Directed prerequisite edges asking for cycle detection / valid ordering maps "
            "directly to Graph Topological Sort (Kahn's BFS or 3-color DFS)."
        ),
    },
    {
        "quest_id": "dynamic_programming_coin_change",
        "title": "Fewest Denominations to Target Sum",
        "prompt_snippet": (
            "Given unlimited supply of integer denominations and a target amount, compute "
            "the minimum count of items needed to sum exactly to the target."
        ),
        "constraints": "1 <= coins.length <= 12, 0 <= amount <= 10^4",
        "correct_pattern_id": "dynamic_programming",
        "signal_explanation": (
            "Greedy fails on arbitrary denominations (e.g. [1,3,4] -> 6), while optimal "
            "substructure + overlapping subproblems dp[a] = 1 + min(dp[a - c]) defines Dynamic Programming."
        ),
    },
    {
        "quest_id": "two_pointers_trapping_rain_water",
        "title": "Accumulated Volume Between Bars",
        "prompt_snippet": (
            "Given an elevation map of non-negative bar heights of width 1, compute how much "
            "water can be trapped after raining using O(1) extra space."
        ),
        "constraints": "1 <= n <= 2*10^4 · O(n) time, O(1) space",
        "correct_pattern_id": "two_pointers",
        "signal_explanation": (
            "Water at index i is bounded by min(max_left, max_right) - h[i]; converging "
            "inward from the shorter boundary lets Two Pointers resolve each position in O(1) space."
        ),
    },
    {
        "quest_id": "trees_max_path_sum",
        "title": "Highest-Weight Any-to-Any Path in Hierarchy",
        "prompt_snippet": (
            "Given a binary hierarchy with positive and negative integer node weights, find "
            "the maximum sum along any simple path starting and ending at any two nodes."
        ),
        "constraints": "1 <= nodes <= 3*10^4 · O(n) single pass",
        "correct_pattern_id": "trees",
        "signal_explanation": (
            "Post-order Tree DFS computes the best downward gain per child while updating "
            "a global split-path maximum (node + max(0, left) + max(0, right))."
        ),
    },
    {
        "quest_id": "design_lru_cache",
        "title": "Bounded Recency Eviction Store",
        "prompt_snippet": (
            "Build a key-value store with fixed capacity supporting get(key) and put(key, val) "
            "in O(1) average time, evicting the least recently accessed entry when full."
        ),
        "constraints": "1 <= capacity <= 3000 · O(1) per operation",
        "correct_pattern_id": "design",
        "signal_explanation": (
            "O(1) key lookup + O(1) recency promotion and tail eviction requires combining "
            "a Hash Map with a Doubly Linked List (Data Structure Design)."
        ),
    },
    {
        "quest_id": "arrays_hashing_subarray_sum_equals_k",
        "title": "Count Contiguous Subarrays Summing to K",
        "prompt_snippet": (
            "Given an integer array that may include negative numbers and an integer k, "
            "return the total number of contiguous subarrays whose elements sum to k."
        ),
        "constraints": "1 <= n <= 2*10^4 · Elements can be negative · O(n)",
        "correct_pattern_id": "arrays_hashing",
        "signal_explanation": (
            "Negative numbers break Sliding Window monotonicity; prefix sums + a frequency "
            "hash map counting previous (prefix - k) values solves it in O(n) (Arrays & Hashing)."
        ),
    },
]

_FALLBACK_PATTERN_CATALOG: dict[str, str] = {
    "arrays_hashing": "Arrays & Hashing",
    "two_pointers": "Two Pointers",
    "sliding_window": "Sliding Window",
    "binary_search": "Binary Search",
    "trees": "Trees",
    "graphs": "Graphs",
    "dynamic_programming": "Dynamic Programming",
    "design": "Design",
    "heaps": "Heaps / Priority Queue",
    "backtracking": "Backtracking",
}


def _sanitize_snippet(text: str, pattern_name: str, pattern_id: str) -> str:
    """Remove explicit pattern labels so curriculum-generated snippets never leak answers."""
    cleaned = text
    candidates = {
        pattern_name,
        pattern_id.replace("_", " "),
        pattern_id,
    }
    # Also mask common short aliases if they belong to the target pattern.
    alias_map = {
        "dynamic_programming": ("DP", "dynamic programming"),
        "binary_search": ("binary search",),
        "sliding_window": ("sliding window",),
        "two_pointers": ("two pointers", "two-pointer"),
        "backtracking": ("backtracking", "backtrack"),
        "heaps": ("heap", "priority queue"),
        "trie": ("trie", "prefix tree"),
        "union_find": ("union find", "disjoint set"),
        "intervals": ("interval",),
        "stack": ("monotonic stack", "stack"),
    }
    for alias in alias_map.get(pattern_id, ()):
        candidates.add(alias)

    for term in sorted(candidates, key=len, reverse=True):
        if term and len(term) >= 2:
            cleaned = re.sub(
                rf"\b{re.escape(term)}\b",
                "the target technique",
                cleaned,
                flags=re.IGNORECASE,
            )
    return cleaned.strip()


def _build_curriculum_pool(
    source: str | None = "fast_track",
) -> tuple[list[dict[str, Any]], dict[str, str]]:
    """Build combined curated + curriculum drill pool and pattern catalog."""
    catalog = dict(_FALLBACK_PATTERN_CATALOG)
    curated_by_id = {c["quest_id"]: c for c in _CURATED_DRILL_BANK}
    pool: list[dict[str, Any]] = list(_CURATED_DRILL_BANK)

    for prob in load_all_problems(source):
        pid = prob["pattern_id"]
        pname = prob["pattern_name"] or pid.replace("_", " ").title()
        catalog[pid] = pname

        qid = prob["problem_id"]
        if qid in curated_by_id:
            continue

        raw_reason = (prob.get("reason_for_selection") or "").strip()
        title = prob["problem_name"]
        difficulty = str(prob.get("difficulty", "medium")).title()
        slice_num = int(prob.get("slice", 0))

        # Build a clean unlabeled prompt snippet that focuses on problem recognition.
        sanitized_reason = (
            _sanitize_snippet(raw_reason, pname, pid) if raw_reason else ""
        )
        if sanitized_reason:
            prompt_snippet = (
                f'Interview scenario ("{title}"): {sanitized_reason} '
                "Which core algorithmic family unlocks the optimal solution?"
            )
        else:
            prompt_snippet = (
                f'Given the classic interview problem "{title}", identify the primary '
                "algorithmic family and invariant that eliminates brute-force overhead."
            )

        # Ensure title itself doesn't accidentally leak the exact pattern name inside snippet.
        prompt_snippet = _sanitize_snippet(prompt_snippet, pname, pid)

        constraints = f"{difficulty} difficulty" + (
            f" · Slice {slice_num}" if slice_num > 0 else ""
        )
        concept = prob.get("concept_name") or pname
        signal_explanation = f'"{title}" trains {pname} ({concept}). ' + (
            raw_reason
            if raw_reason
            else "Focus on the bottleneck eliminated from brute force."
        )

        pool.append(
            {
                "quest_id": qid,
                "title": title,
                "prompt_snippet": prompt_snippet,
                "constraints": constraints,
                "correct_pattern_id": pid,
                "signal_explanation": signal_explanation,
            }
        )

    return pool, catalog


def generate_pattern_drill(
    count: int = 5,
    *,
    seed: int | None = None,
    weak_patterns: list[str] | None = None,
    source: str | None = "fast_track",
) -> list[dict[str, Any]]:
    """Return ``count`` unlabeled pattern-recognition drill cards with 4 choices each.

    Prioritizes curated cards and cards from ``weak_patterns`` when provided so
    3-minute drills directly reinforce the learner's active growth areas.
    """
    rng = random.Random(seed)
    pool, catalog = _build_curriculum_pool(source)
    if not pool:
        return []

    weak_set = set(weak_patterns or [])
    curated_ids = {c["quest_id"] for c in _CURATED_DRILL_BANK}

    priority_cards = [
        c
        for c in pool
        if c["correct_pattern_id"] in weak_set or c["quest_id"] in curated_ids
    ]
    other_cards = [c for c in pool if c not in priority_cards]
    rng.shuffle(priority_cards)
    rng.shuffle(other_cards)

    ordered = priority_cards + other_cards
    selected = ordered[: max(1, min(count, len(ordered)))]

    all_pids = list(catalog.keys())
    items: list[dict[str, Any]] = []
    for card in selected:
        correct = card["correct_pattern_id"]
        distractors = [p for p in all_pids if p != correct]
        rng.shuffle(distractors)
        choice_ids = [correct, *distractors[:3]]
        rng.shuffle(choice_ids)
        items.append(
            {
                "quest_id": card["quest_id"],
                "title": card["title"],
                "prompt_snippet": card["prompt_snippet"],
                "constraints": card["constraints"],
                "choices": [
                    {"pattern_id": pid, "pattern_name": catalog[pid]}
                    for pid in choice_ids
                ],
                "correct_pattern_id": correct,
                "signal_explanation": card["signal_explanation"],
            }
        )
    return items
