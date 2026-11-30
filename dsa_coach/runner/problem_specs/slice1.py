"""Curated Slice-1 ProblemSpecs covering arrays, strings, binary search, trees, graphs, DP, and design."""

from __future__ import annotations

from . import ProblemSpec, ProblemTestCase

SLICE1_SPECS: list[ProblemSpec] = [
    ProblemSpec(
        problem_id="arrays_hashing_two_sum",
        summary=(
            "Given an integer array `nums` and an integer `target`, return indices of the "
            "two numbers such that they add up to `target`. Assume exactly one solution."
        ),
        entrypoint="two_sum",
        adapter="unordered_list",
        starter_code=(
            "def two_sum(nums: list[int], target: int) -> list[int]:\n"
            "    # Return the indices of two elements summing to target.\n"
            "    raise NotImplementedError\n"
        ),
        cases=[
            ProblemTestCase("basic", [[2, 7, 11, 15], 9], [0, 1]),
            ProblemTestCase("middle_pair", [[3, 2, 4], 6], [1, 2]),
            ProblemTestCase("duplicate_values", [[3, 3], 6], [0, 1]),
            ProblemTestCase("negatives", [[-3, 4, 3, 90], 0], [0, 2], hidden=True),
            ProblemTestCase("zero_target", [[0, 4, 3, 0], 0], [0, 3], hidden=True),
        ],
    ),
    ProblemSpec(
        problem_id="sliding_window_minimum_window_substring",
        summary=(
            "Given strings `s` and `t`, return the shortest substring of `s` that contains "
            'every character in `t` (including duplicates). Return `""` if no such substring exists.'
        ),
        entrypoint="min_window",
        adapter="function",
        starter_code=(
            "def min_window(s: str, t: str) -> str:\n"
            "    # Return the minimum window substring of s containing all chars of t.\n"
            "    raise NotImplementedError\n"
        ),
        cases=[
            ProblemTestCase("classic", ["ADOBECODEBANC", "ABC"], "BANC"),
            ProblemTestCase("single_char", ["a", "a"], "a"),
            ProblemTestCase("impossible_duplicates", ["a", "aa"], ""),
            ProblemTestCase("exact_match", ["aa", "aa"], "aa", hidden=True),
            ProblemTestCase("missing_char", ["abcdef", "xyz"], "", hidden=True),
        ],
    ),
    ProblemSpec(
        problem_id="binary_search_rotated_sorted_array",
        summary=(
            "Given a strictly increasing array `nums` rotated at an unknown pivot and an integer "
            "`target`, return the index of `target` in O(log n) time, or `-1` if absent."
        ),
        entrypoint="search",
        adapter="function",
        starter_code=(
            "def search(nums: list[int], target: int) -> int:\n"
            "    # Return index of target in rotated sorted array, or -1.\n"
            "    raise NotImplementedError\n"
        ),
        cases=[
            ProblemTestCase("found_right_half", [[4, 5, 6, 7, 0, 1, 2], 0], 4),
            ProblemTestCase("not_found", [[4, 5, 6, 7, 0, 1, 2], 3], -1),
            ProblemTestCase("single_missing", [[1], 0], -1),
            ProblemTestCase("two_elements_rotated", [[3, 1], 1], 1, hidden=True),
            ProblemTestCase("unrotated", [[1, 2, 3, 4, 5], 4], 3, hidden=True),
        ],
    ),
    ProblemSpec(
        problem_id="trees_max_path_sum",
        summary=(
            "Given the `root` of a binary tree (`TreeNode(val, left, right)`), return the "
            "maximum path sum of any non-empty path (a path may start and end at any node)."
        ),
        entrypoint="max_path_sum",
        adapter="tree_function",
        starter_code=(
            "# TreeNode(val=0, left=None, right=None) is provided at runtime.\n"
            "def max_path_sum(root) -> int:\n"
            "    # Return the maximum path sum in the binary tree.\n"
            "    raise NotImplementedError\n"
        ),
        cases=[
            ProblemTestCase("simple_three", [[1, 2, 3]], 6),
            ProblemTestCase(
                "skip_negative_root", [[-10, 9, 20, None, None, 15, 7]], 42
            ),
            ProblemTestCase("all_negative_single", [[-3]], -3),
            ProblemTestCase("all_negative_tree", [[-2, -1]], -1, hidden=True),
            ProblemTestCase(
                "deep_branch",
                [[5, 4, 8, 11, None, 13, 4, 7, 2, None, None, None, 1]],
                48,
                hidden=True,
            ),
        ],
    ),
    ProblemSpec(
        problem_id="graphs_number_of_islands",
        summary=(
            "Given an m x n 2D grid of `'1'` (land) and `'0'` (water), return the number of "
            "horizontally or vertically connected islands."
        ),
        entrypoint="num_islands",
        adapter="function",
        starter_code=(
            "def num_islands(grid: list[list[str]]) -> int:\n"
            "    # Return the total count of connected islands.\n"
            "    raise NotImplementedError\n"
        ),
        cases=[
            ProblemTestCase(
                "single_island",
                [
                    [
                        ["1", "1", "1", "1", "0"],
                        ["1", "1", "0", "1", "0"],
                        ["1", "1", "0", "0", "0"],
                        ["0", "0", "0", "0", "0"],
                    ]
                ],
                1,
            ),
            ProblemTestCase(
                "three_islands",
                [
                    [
                        ["1", "1", "0", "0", "0"],
                        ["1", "1", "0", "0", "0"],
                        ["0", "0", "1", "0", "0"],
                        ["0", "0", "0", "1", "1"],
                    ]
                ],
                3,
            ),
            ProblemTestCase("all_water", [[["0", "0"], ["0", "0"]]], 0),
            ProblemTestCase("single_land", [[["1"]]], 1, hidden=True),
        ],
    ),
    ProblemSpec(
        problem_id="graphs_course_schedule",
        summary=(
            "Given `num_courses` and prerequisite pairs `[course, prereq]`, return `True` if "
            "you can finish all courses (i.e. the prerequisite graph has no cycle)."
        ),
        entrypoint="can_finish",
        adapter="function",
        starter_code=(
            "def can_finish(num_courses: int, prerequisites: list[list[int]]) -> bool:\n"
            "    # Return True if all courses can be completed without cycles.\n"
            "    raise NotImplementedError\n"
        ),
        cases=[
            ProblemTestCase("acyclic_pair", [2, [[1, 0]]], True),
            ProblemTestCase("two_cycle", [2, [[1, 0], [0, 1]]], False),
            ProblemTestCase("diamond_dag", [4, [[1, 0], [2, 0], [3, 1], [3, 2]]], True),
            ProblemTestCase("self_loop", [3, [[1, 1]]], False, hidden=True),
            ProblemTestCase("no_prereqs", [3, []], True, hidden=True),
        ],
    ),
    ProblemSpec(
        problem_id="dynamic_programming_coin_change",
        summary=(
            "Given coin denominations `coins` and a total `amount`, return the fewest number "
            "of coins needed to make `amount`, or `-1` if impossible."
        ),
        entrypoint="coin_change",
        adapter="function",
        starter_code=(
            "def coin_change(coins: list[int], amount: int) -> int:\n"
            "    # Return minimum coins to sum to amount, or -1.\n"
            "    raise NotImplementedError\n"
        ),
        cases=[
            ProblemTestCase("classic", [[1, 2, 5], 11], 3),
            ProblemTestCase("impossible", [[2], 3], -1),
            ProblemTestCase("zero_amount", [[1], 0], 0),
            ProblemTestCase("greedy_trap", [[1, 3, 4], 6], 2, hidden=True),
            ProblemTestCase("large_coin", [[186, 419, 83, 408], 6249], 20, hidden=True),
        ],
    ),
    ProblemSpec(
        problem_id="design_lru_cache",
        summary=(
            "Design an `LRUCache(capacity)` supporting `get(key) -> int` and `put(key, value)` "
            "in O(1) average time, evicting the least recently used key on overflow."
        ),
        entrypoint="LRUCache",
        adapter="stateful_class",
        starter_code=(
            "class LRUCache:\n"
            "    def __init__(self, capacity: int):\n"
            "        raise NotImplementedError\n\n"
            "    def get(self, key: int) -> int:\n"
            "        raise NotImplementedError\n\n"
            "    def put(self, key: int, value: int) -> None:\n"
            "        raise NotImplementedError\n"
        ),
        cases=[
            ProblemTestCase(
                "leetcode_example",
                [
                    [
                        "LRUCache",
                        "put",
                        "put",
                        "get",
                        "put",
                        "get",
                        "put",
                        "get",
                        "get",
                        "get",
                    ],
                    [[2], [1, 1], [2, 2], [1], [3, 3], [2], [4, 4], [1], [3], [4]],
                ],
                [None, None, None, 1, None, -1, None, -1, 3, 4],
            ),
            ProblemTestCase(
                "update_refreshes_recency",
                [
                    ["LRUCache", "put", "put", "put", "put", "get", "get"],
                    [[2], [2, 1], [1, 1], [2, 3], [4, 1], [1], [2]],
                ],
                [None, None, None, None, None, -1, 3],
            ),
            ProblemTestCase(
                "capacity_one",
                [
                    ["LRUCache", "put", "get", "put", "get", "get"],
                    [[1], [2, 1], [2], [3, 2], [2], [3]],
                ],
                [None, None, 1, None, -1, 2],
                hidden=True,
            ),
        ],
    ),
]
