"""TDD tests for Phase 3: Hardened local Python runner, 8 Slice-1 ProblemSpecs, and jedi autocomplete."""

from __future__ import annotations

import asyncio
import os
import time
from pathlib import Path

import httpx
import pytest

from dsa_coach.api.app import create_app
from dsa_coach.runner import completer
from dsa_coach.runner.completer import get_python_completions
from dsa_coach.runner.executor import MAX_OUTPUT_BYTES, run_solution_code
from dsa_coach.runner.problem_specs import get_problem_spec, list_problem_spec_ids

REFERENCE_SOLUTIONS: dict[str, str] = {
    "arrays_hashing_two_sum": """
def two_sum(nums: list[int], target: int) -> list[int]:
    seen = {}
    for i, n in enumerate(nums):
        comp = target - n
        if comp in seen:
            return [seen[comp], i]
        seen[n] = i
    return []
""",
    "sliding_window_minimum_window_substring": """
from collections import Counter

def min_window(s: str, t: str) -> str:
    if not t or not s:
        return ""
    need = Counter(t)
    required = len(need)
    window = {}
    formed = 0
    left = 0
    best = (float("inf"), 0, 0)
    for right, ch in enumerate(s):
        window[ch] = window.get(ch, 0) + 1
        if ch in need and window[ch] == need[ch]:
            formed += 1
        while formed == required:
            if right - left + 1 < best[0]:
                best = (right - left + 1, left, right)
            lch = s[left]
            window[lch] -= 1
            if lch in need and window[lch] < need[lch]:
                formed -= 1
            left += 1
    return "" if best[0] == float("inf") else s[best[1]:best[2] + 1]
""",
    "binary_search_rotated_sorted_array": """
def search(nums: list[int], target: int) -> int:
    lo, hi = 0, len(nums) - 1
    while lo <= hi:
        mid = (lo + hi) // 2
        if nums[mid] == target:
            return mid
        if nums[lo] <= nums[mid]:
            if nums[lo] <= target < nums[mid]:
                hi = mid - 1
            else:
                lo = mid + 1
        else:
            if nums[mid] < target <= nums[hi]:
                lo = mid + 1
            else:
                hi = mid - 1
    return -1
""",
    "trees_max_path_sum": """
def max_path_sum(root) -> int:
    best = float("-inf")
    def dfs(node):
        nonlocal best
        if not node:
            return 0
        left = max(0, dfs(node.left))
        right = max(0, dfs(node.right))
        best = max(best, node.val + left + right)
        return node.val + max(left, right)
    dfs(root)
    return int(best)
""",
    "graphs_number_of_islands": """
def num_islands(grid: list[list[str]]) -> int:
    if not grid:
        return 0
    rows, cols = len(grid), len(grid[0])
    count = 0
    def dfs(r, c):
        if r < 0 or r >= rows or c < 0 or c >= cols or grid[r][c] != "1":
            return
        grid[r][c] = "0"
        dfs(r + 1, c); dfs(r - 1, c); dfs(r, c + 1); dfs(r, c - 1)
    for r in range(rows):
        for c in range(cols):
            if grid[r][c] == "1":
                count += 1
                dfs(r, c)
    return count
""",
    "graphs_course_schedule": """
from collections import deque

def can_finish(num_courses: int, prerequisites: list[list[int]]) -> bool:
    adj = [[] for _ in range(num_courses)]
    indeg = [0] * num_courses
    for course, pre in prerequisites:
        adj[pre].append(course)
        indeg[course] += 1
    q = deque(i for i in range(num_courses) if indeg[i] == 0)
    taken = 0
    while q:
        u = q.popleft()
        taken += 1
        for v in adj[u]:
            indeg[v] -= 1
            if indeg[v] == 0:
                q.append(v)
    return taken == num_courses
""",
    "dynamic_programming_coin_change": """
def coin_change(coins: list[int], amount: int) -> int:
    dp = [amount + 1] * (amount + 1)
    dp[0] = 0
    for a in range(1, amount + 1):
        for c in coins:
            if c <= a:
                dp[a] = min(dp[a], dp[a - c] + 1)
    return dp[amount] if dp[amount] <= amount else -1
""",
    "design_lru_cache": """
from collections import OrderedDict

class LRUCache:
    def __init__(self, capacity: int):
        self.cap = capacity
        self.od = OrderedDict()

    def get(self, key: int) -> int:
        if key not in self.od:
            return -1
        self.od.move_to_end(key)
        return self.od[key]

    def put(self, key: int, value: int) -> None:
        if key in self.od:
            self.od.move_to_end(key)
        self.od[key] = value
        if len(self.od) > self.cap:
            self.od.popitem(last=False)
""",
}


@pytest.mark.asyncio
@pytest.mark.parametrize("quest_id", sorted(REFERENCE_SOLUTIONS.keys()))
async def test_all_eight_slice1_problem_specs_pass_reference_solutions(quest_id: str):
    """Every authored Slice-1 ProblemSpec passes all curated tests against its reference solution."""
    spec = get_problem_spec(quest_id)
    assert spec is not None
    assert len(list_problem_spec_ids()) >= 8

    res = await run_solution_code(quest_id, REFERENCE_SOLUTIONS[quest_id])
    assert res.mode == "curated_suite"
    assert res.passed is True, f"{quest_id} failed: {res.cases} stderr={res.stderr}"
    assert res.passed_count == res.total_count
    assert res.total_count >= 3


@pytest.mark.asyncio
async def test_runner_wrong_answer_and_syntax_error():
    """Wrong answer reports failing cases; syntax error surfaces clean stderr."""
    wrong = await run_solution_code(
        "arrays_hashing_two_sum", "def two_sum(nums, target):\n    return [0, 0]\n"
    )
    assert wrong.mode == "curated_suite"
    assert wrong.passed is False
    assert any(not c.passed for c in wrong.cases)

    syntax = await run_solution_code("arrays_hashing_two_sum", "def two_sum(:\n")
    assert syntax.passed is False
    assert "SyntaxError" in syntax.stderr


def _is_running(pid: int) -> bool:
    """False for a killed process, also if a container never cleans it up."""
    try:
        os.kill(pid, 0)
        state = Path(f"/proc/{pid}/stat").read_text().rpartition(")")[2].split()[0]
    except ProcessLookupError:
        return False
    except FileNotFoundError:  # macOS has no /proc
        return True
    return state != "Z"


@pytest.mark.asyncio
async def test_runner_timeout_kills_spawned_child_process_group():
    """Infinite loop + spawned child process are both terminated cleanly via process-group kill."""
    code = """
import subprocess, sys, time
p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
print(f"CHILD_PID={p.pid}", flush=True)
while True:
    time.sleep(0.05)
"""
    res = await run_solution_code("unspec_script_test", code, timeout_seconds=0.6)
    assert res.timed_out is True
    assert res.passed is False

    # Verify spawned child PID is gone!
    pid = None
    for line in res.stdout.splitlines():
        if line.startswith("CHILD_PID="):
            pid = int(line.split("=", 1)[1].strip())
    assert pid is not None
    assert not _is_running(pid)


@pytest.mark.asyncio
async def test_runner_bounds_stdout_flood_and_strips_secret_env(monkeypatch):
    """Stdout flood is hard-capped and API keys are never leaked to user code."""
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-secret-do-not-leak")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-openai-secret-do-not-leak")

    secret_check = """
import os
print("ANT=", os.environ.get("ANTHROPIC_API_KEY"))
print("OAI=", os.environ.get("OPENAI_API_KEY"))
"""
    res_env = await run_solution_code("unspec_env_check", secret_check)
    assert res_env.mode == "script_only"
    assert "no curated test suite" in (res_env.notice or "").lower()
    assert "sk-ant-secret" not in res_env.stdout
    assert "sk-openai-secret" not in res_env.stdout
    assert "ANT= None" in res_env.stdout

    flood = """
for _ in range(5000):
    print("A" * 200)
"""
    res_flood = await run_solution_code("unspec_flood", flood, timeout_seconds=1.5)
    assert len(res_flood.stdout.encode("utf-8")) <= MAX_OUTPUT_BYTES + 256


@pytest.mark.asyncio
async def test_jedi_completer_suggests_heapq_methods():
    """jedi completer returns Python 3 stdlib completions accurately."""
    items = await get_python_completions("import heapq\nheapq.", line=2, column=6)
    labels = {item["label"] for item in items}
    assert "heappush" in labels
    assert "heappop" in labels


@pytest.mark.asyncio
async def test_api_run_and_editor_complete_endpoints(tmp_path: Path):
    """Verify POST /api/solutions/{id}/run and POST /api/editor/complete end-to-end."""
    app = create_app(
        db_path=tmp_path / "runner_api.db",
        solutions_dir=tmp_path / "solutions",
        csrf_token="runner-csrf",
        allow_test_host=True,
    )
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://127.0.0.1:8000"
        ) as client:
            headers = {
                "X-Coach-Token": "runner-csrf",
                "Origin": "http://127.0.0.1:8000",
            }
            sol = await client.get("/api/solutions/arrays_hashing_two_sum")
            assert sol.status_code == 200
            assert sol.json()["has_curated_tests"] is True
            assert "def two_sum" in sol.json()["content"]

            run_resp = await client.post(
                "/api/solutions/arrays_hashing_two_sum/run",
                json={"code": REFERENCE_SOLUTIONS["arrays_hashing_two_sum"]},
                headers=headers,
            )
            assert run_resp.status_code == 200
            run_data = run_resp.json()
            assert run_data["mode"] == "curated_suite"
            assert run_data["passed"] is True

            comp_resp = await client.post(
                "/api/editor/complete",
                json={"code": "import heapq\nheapq.", "line": 2, "column": 6},
                headers=headers,
            )
            assert comp_resp.status_code == 200
            labels = {i["label"] for i in comp_resp.json()["items"]}
            assert "heappush" in labels


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "signature",
    [
        "",
        "def twoSum(nums, target):",
        "def twoSum(self, nums: List[int], target: int):",
        "class Solution:\n    def twoSum(self, nums: List[int], target: int):",
        "def solve(nums, target):",
    ],
)
async def test_snippet_adaptation_and_replay(signature):
    from textwrap import indent

    body = """seen = {}
for i, n in enumerate(nums):
    if target - n in seen:
        return [seen[target - n], i]
    seen[n] = i"""
    snippet = (
        signature
        + "\n"
        + indent(
            body,
            "        "
            if signature.startswith("class")
            else "    "
            if signature
            else "",
        )
    )
    result = await run_solution_code("arrays_hashing_two_sum", snippet, trace=True)
    assert result.passed and result.passed_count == 5, result.stderr
    assert result.trace and 0 < len(result.trace["steps"]) <= 60
    assert any(step["pointers"].get("i") == 1 for step in result.trace["steps"])
    assert "-3" not in str(result.trace)


@pytest.mark.asyncio
async def test_scratch_never_awards_suite_credit():
    for q in ("scratch", "arrays_hashing_two_sum"):
        result = await run_solution_code(
            q, "total=0\nfor i in range(100):\n    total+=i\nprint(total)", trace=True
        )
        assert result.mode == "script_only" and result.total_count == 0
        assert result.stdout.strip() == "4950"
        assert result.trace and len(result.trace["steps"]) == 60


@pytest.mark.asyncio
async def test_scratch_recognizes_unique_method_but_leaves_explicit_script_alone():
    source = (
        "class Solution:\n    def twoSum(self, nums, target):\n        return [0, 1]\n"
    )
    matched = await run_solution_code("scratch", source)
    assert matched.total_count == 5 and not matched.passed
    script = await run_solution_code("scratch", source + "print('explicit')\n")
    assert script.mode == "script_only" and script.stdout.strip() == "explicit"


@pytest.mark.asyncio
async def test_replay_prefers_first_visible_failure():
    result = await run_solution_code(
        "arrays_hashing_two_sum",
        "def two_sum(nums,target):\n    return [0,1]",
        trace=True,
    )
    assert not result.passed and result.trace
    assert "middle_pair" in result.trace["subtitle"]
    assert "-3" not in str(result.trace)


@pytest.mark.asyncio
async def test_replay_keeps_pointer_after_many_locals():
    source = (
        "nums = [1,2]\n"
        + "\n".join(f"local{k}=0" for k in range(14))
        + "\ni=1\nprint(i)"
    )
    result = await run_solution_code("scratch", source, trace=True)
    assert result.trace and any(
        step["pointers"].get("i") == 1 for step in result.trace["steps"]
    )


@pytest.mark.asyncio
async def test_replay_preserves_linked_cycle():
    result = await run_solution_code(
        "scratch",
        "head=ListNode(1)\nhead.next=ListNode(2)\nhead.next.next=head\nprint(head.val)",
        trace=True,
    )
    assert result.trace
    final = result.trace["steps"][-1]
    assert [node["label"] for node in final["nodes"]] == ["1", "2"]
    assert [(edge["from"], edge["to"]) for edge in final["edges"]] == [
        ("0", "1"),
        ("1", "0"),
    ]


@pytest.mark.asyncio
async def test_completions_never_use_jedi_at_the_same_time(monkeypatch):
    """Jedi is not thread safe: two calls at once can freeze the whole server."""
    active = 0
    most = 0

    def complete(*_args):
        nonlocal active, most
        active += 1
        most = max(most, active)
        time.sleep(0.02)
        active -= 1
        return [{"label": "ok"}]

    monkeypatch.setattr(completer, "_complete_sync", complete)
    results = await asyncio.gather(
        *(get_python_completions("x = 1", line=1, column=1) for _ in range(6))
    )
    assert results == [[{"label": "ok"}]] * 6
    assert most == 1
