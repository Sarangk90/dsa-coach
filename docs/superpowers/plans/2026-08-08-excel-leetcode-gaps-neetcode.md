# Excel LeetCode Gaps → NeetCode 150 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add seven missing LeetCode-style practice problems to `curriculum.neetcode_150` in `quests.json` so they appear on the dashboard under the correct patterns.

**Architecture:** Content-only change. Extend existing NeetCode 150 concept `practice_problems` lists; no new patterns, concepts, schema, or Python modules. A small regression test in `tests/web/` asserts placement via `load_all_problems("neetcode_150")`.

**Tech Stack:** `quests.json` (V2 curriculum), `dsa_coach.web.data.load_all_problems`, pytest.

## Global Constraints

- Add only to `curriculum.neetcode_150` — never duplicate into Fast Track.
- Match existing NeetCode 150 problem field shape (`problem_id`, `problem_name`, `difficulty`, `url`, `estimated_time_minutes`, `reason_for_selection`, `solution_approaches`, `tags`).
- Do not add classic non-LeetCode topics (sorts, Hanoi, Factorial, Activity Selection).
- Do not recategorize existing problems.
- No DB migrations.

## File map

| File | Responsibility |
| --- | --- |
| `tests/web/test_excel_leetcode_gaps.py` | Failing-then-passing assertions for the seven additions |
| `quests.json` | Append the seven practice problems under the specified concepts |

---

### Task 1: Regression test for the seven NeetCode 150 additions

**Files:**
- Create: `tests/web/test_excel_leetcode_gaps.py`
- Modify: (none yet)
- Test: `tests/web/test_excel_leetcode_gaps.py`

**Interfaces:**
- Consumes: `dsa_coach.web.data.load_all_problems(source: str | None) -> list[dict]`
- Produces: assertions that later tasks must satisfy (problem_id → pattern_id mapping)

- [ ] **Step 1: Write the failing test**

```python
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
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/web/test_excel_leetcode_gaps.py -v`

Expected: FAIL with `missing from neetcode_150: trees_symmetric_tree` (or similar).

- [ ] **Step 3: Append the seven problems to `quests.json`**

Modify `quests.json` only — append one object to each concept's `practice_problems`:

1. `trees` / `trees_neetcode_depth` ← Symmetric Tree, Convert Sorted Array to BST
2. `two_pointers` / `two_pointers_neetcode_depth` ← 4Sum
3. `linked_lists` / `linked_lists_neetcode_depth` ← Swap Nodes in Pairs
4. `stack` / `stack_neetcode_depth` ← Implement Queue using Stacks
5. `dynamic_programming` / `dynamic_programming_1d_neetcode_depth` ← Combination Sum IV
6. `math_geometry` / `math_geometry_neetcode_depth` ← Count Primes

Use the concrete JSON from `docs/superpowers/specs/2026-08-08-combination-sum-iv-neetcode-design.md` (Concrete entries section), with:

```json
{
  "problem_id": "...",
  "problem_name": "...",
  "difficulty": "...",
  "estimated_time_minutes": 20,
  "url": "https://leetcode.com/problems/<slug>",
  "reason_for_selection": "...",
  "solution_approaches": ["..."],
  "tags": ["...", "neetcode-150"]
}
```

`estimated_time_minutes`: Easy → 20, Medium → 30.

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/web/test_excel_leetcode_gaps.py tests/web/test_source_filter.py -v`

Expected: all PASS.

- [ ] **Step 5: Verify slug uniqueness**

Run:

```bash
python - <<'PY'
import json
from pathlib import Path
from urllib.parse import urlparse
from collections import Counter

data = json.loads(Path("quests.json").read_text())
slugs = []
for mode in ("fast_track", "neetcode_150"):
    for pat in data["curriculum"][mode]:
        for c in pat.get("concepts", []):
            for p in c.get("practice_problems", []):
                url = p.get("url") or p.get("leetcode_url") or ""
                parts = urlparse(url).path.strip("/").split("/")
                if "problems" in parts:
                    i = parts.index("problems")
                    if i + 1 < len(parts):
                        slugs.append(parts[i + 1])
for s in [
    "symmetric-tree",
    "convert-sorted-array-to-binary-search-tree",
    "4sum",
    "swap-nodes-in-pairs",
    "implement-queue-using-stacks",
    "combination-sum-iv",
    "count-primes",
]:
    assert Counter(slugs)[s] == 1, (s, Counter(slugs)[s])
print("ok")
PY
```

Expected: `ok`

- [ ] **Step 6: Commit** (only if the user asks)

```bash
git add quests.json tests/web/test_excel_leetcode_gaps.py docs/superpowers/specs/2026-08-08-combination-sum-iv-neetcode-design.md
git commit -m "$(cat <<'EOF'
Add missing Excel LeetCode practice problems to NeetCode 150.

EOF
)"
```
