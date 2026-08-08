"""Regression: Excel LeetCode gaps must exist under NeetCode 150."""

from dsa_coach.web.data import load_all_problems

EXPECTED = {
    "trees_symmetric_tree": "trees",
    "trees_convert_sorted_array_to_bst": "trees",
    "two_pointers_4sum": "two_pointers",
    "linked_lists_swap_nodes_in_pairs": "linked_lists",
    "stack_implement_queue_using_stacks": "stack",
    "dynamic_programming_combination_sum_iv": "dynamic_programming",
    "math_geometry_count_primes": "math_geometry",
}

EXPECTED_SLUGS = {
    "trees_symmetric_tree": "symmetric-tree",
    "trees_convert_sorted_array_to_bst": "convert-sorted-array-to-binary-search-tree",
    "two_pointers_4sum": "4sum",
    "linked_lists_swap_nodes_in_pairs": "swap-nodes-in-pairs",
    "stack_implement_queue_using_stacks": "implement-queue-using-stacks",
    "dynamic_programming_combination_sum_iv": "combination-sum-iv",
    "math_geometry_count_primes": "count-primes",
}


def test_excel_leetcode_gaps_present_in_neetcode_150():
    problems = load_all_problems("neetcode_150")
    by_id = {p["problem_id"]: p for p in problems}

    for problem_id, pattern_id in EXPECTED.items():
        assert problem_id in by_id, f"missing from neetcode_150: {problem_id}"
        row = by_id[problem_id]
        assert row["pattern_id"] == pattern_id
        assert row["source"] == "neetcode_150"
        assert EXPECTED_SLUGS[problem_id] in row["leetcode_url"]


def test_excel_leetcode_gaps_not_duplicated_in_fast_track():
    ft_ids = {p["problem_id"] for p in load_all_problems("fast_track")}
    for problem_id in EXPECTED:
        assert problem_id not in ft_ids
