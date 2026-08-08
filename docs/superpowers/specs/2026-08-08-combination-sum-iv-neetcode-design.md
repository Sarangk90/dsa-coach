# Add Excel LeetCode gaps to NeetCode 150 — design

Date: 2026-08-08
Status: approved for planning

## Problem

Practice lists (Blind 75–style + a broader Excel sheet) were compared against the
existing Fast Track and NeetCode 150 curricula in `quests.json`.

NeetCode 150 in this project is a depth/supplement layer on top of Fast Track,
not a full duplicate of the official NeetCode 150 set. Problems that already
live in Fast Track must not be re-added under NeetCode 150.

Several LeetCode-style Excel rows are absent from both sources and should be
added under NeetCode 150 in the correct categories.

## Goals

- Add the missing LeetCode-style problems to `curriculum.neetcode_150`.
- Place each problem under the existing pattern/concept that matches its
  category (no new patterns/concepts unless required — none are required).
- Keep schema and field shape consistent with neighboring NeetCode 150 practice
  problems.
- Leave Fast Track unchanged.

## Non-goals

- Do not duplicate any problem already present in Fast Track or NeetCode 150.
- Do not add classic non-LeetCode algorithm topics (Factorial, Tower of Hanoi,
  sorting algorithms, Activity Selection, generic BFS/DFS/Knapsack rows).
- Do not recategorize existing problems.
- No database migrations, tool changes, or dashboard code changes.

## Deduplication summary

- Blind 75–style list: only Combination Sum IV was missing from the union.
- Excel LeetCode-style gaps (after excluding classics): Symmetric Tree,
  Convert Sorted Array to Binary Search Tree, 4Sum, Swap Nodes in Pairs,
  Implement Queue using Stacks, Combination Sum IV, Count Primes (Sieve proxy).
- Conceptual Excel rows with only related coverage are intentionally skipped
  (Knapsack → Partition Equal Subset Sum already exists; generic BFS/DFS/etc.).

## Problems to add

All under `curriculum.neetcode_150`:

| Problem | Pattern | Concept | Difficulty | URL slug |
| --- | --- | --- | --- | --- |
| Symmetric Tree | `trees` | `trees_neetcode_depth` | Easy | `symmetric-tree` |
| Convert Sorted Array to Binary Search Tree | `trees` | `trees_neetcode_depth` | Easy | `convert-sorted-array-to-binary-search-tree` |
| 4Sum | `two_pointers` | `two_pointers_neetcode_depth` | Medium | `4sum` |
| Swap Nodes in Pairs | `linked_lists` | `linked_lists_neetcode_depth` | Medium | `swap-nodes-in-pairs` |
| Implement Queue using Stacks | `stack` | `stack_neetcode_depth` | Easy | `implement-queue-using-stacks` |
| Combination Sum IV | `dynamic_programming` | `dynamic_programming_1d_neetcode_depth` | Medium | `combination-sum-iv` |
| Count Primes | `math_geometry` | `math_geometry_neetcode_depth` | Medium | `count-primes` |

## Entry shape

Each append uses the NeetCode 150 practice-problem shape (no Fast Track–only
fields like `leetcode_url` / `is_completed` / `attempts`):

```json
{
  "problem_id": "<pattern>_<snake_name>",
  "problem_name": "<Title>",
  "difficulty": "Easy|Medium|Hard",
  "estimated_time_minutes": 20,
  "url": "https://leetcode.com/problems/<slug>",
  "reason_for_selection": "<short why>",
  "solution_approaches": ["..."],
  "tags": ["<pattern-tag>", "neetcode-150"]
}
```

### Concrete entries

1. **Symmetric Tree** — `trees_symmetric_tree`  
   Approaches: recursive mirror check; iterative BFS/queue pairs.  
   Tags: `tree`, `neetcode-150`

2. **Convert Sorted Array to Binary Search Tree** — `trees_convert_sorted_array_to_bst`  
   Approaches: mid as root recursively.  
   Tags: `tree`, `bst`, `neetcode-150`

3. **4Sum** — `two_pointers_4sum`  
   Approaches: sort + nested loops + two pointers; skip duplicates.  
   Tags: `two-pointers`, `neetcode-150`

4. **Swap Nodes in Pairs** — `linked_lists_swap_nodes_in_pairs`  
   Approaches: iterative pointer rewiring; recursive swap.  
   Tags: `linked-list`, `neetcode-150`

5. **Implement Queue using Stacks** — `stack_implement_queue_using_stacks`  
   Approaches: two-stack amortized O(1).  
   Tags: `stack`, `queue`, `neetcode-150`

6. **Combination Sum IV** — `dynamic_programming_combination_sum_iv`  
   Approaches: top-down memoization; bottom-up DP O(target * n).  
   Tags: `dp`, `neetcode-150`, `blind-75`

7. **Count Primes** — `math_geometry_count_primes`  
   Approaches: Sieve of Eratosthenes.  
   Tags: `math`, `sieve`, `neetcode-150`  
   Note: Excel listed “Sieve of Eratosthenes”; Count Primes is the LC proxy.

## Verification

After the edit:

1. All seven `problem_id`s exist under the specified NeetCode 150 concepts.
2. None of the seven exist under Fast Track.
3. Each LeetCode slug appears exactly once in `quests.json`.
4. Dashboard NeetCode 150 / All source views surface the new rows; Fast Track
   view is unchanged.

## Risks

- Low: JSON-only content change.
- Count Primes is a proxy for “Sieve of Eratosthenes” rather than a literal
  named sieve problem — acceptable and explicit in tags/reason.
