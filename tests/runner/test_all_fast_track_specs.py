"""Verification suite covering all 93 Fast Track ProblemSpecs, all runner adapters, and solution API fields."""

from __future__ import annotations

import ast
from pathlib import Path

import httpx
import pytest

from dsa_coach.api.app import create_app
from dsa_coach.curriculum import load_all_problems
from dsa_coach.runner.executor import run_solution_code
from dsa_coach.runner.problem_specs import get_problem_spec, list_problem_spec_ids

VALID_ADAPTERS = {
    "function",
    "unordered_list",
    "unordered_nested_list",
    "in_place",
    "float_close",
    "palindrome_len",
    "topo_order",
    "alien_order",
    "tree_function",
    "tree_return_function",
    "tree_lca_bst",
    "tree_codec",
    "linked_list_return",
    "linked_list_cycle",
    "linked_list_k_merge",
    "linked_list_reorder",
    "linked_list_copy_random",
    "graph_clone",
    "stateful_class",
}


def test_every_fast_track_problem_has_complete_valid_spec():
    """All 93 Fast Track problems have a complete ProblemSpec with examples, constraints, starter code, and tests."""
    fast_track = load_all_problems("fast_track")
    assert len(fast_track) == 93

    missing = []
    for item in fast_track:
        pid = item["problem_id"]
        spec = get_problem_spec(pid)
        if spec is None:
            missing.append(pid)
            continue

        assert spec.problem_id == pid
        assert spec.summary.strip(), f"{pid}: empty summary"
        assert len(spec.examples) >= 1, f"{pid}: missing examples"
        assert len(spec.constraints) >= 1, f"{pid}: missing constraints"
        assert len(spec.cases) >= 4, (
            f"{pid}: expected >= 4 test cases, got {len(spec.cases)}"
        )
        assert spec.adapter in VALID_ADAPTERS, f"{pid}: invalid adapter {spec.adapter}"

        tree = ast.parse(spec.starter_code)
        top_defs = {
            node.name
            for node in tree.body
            if isinstance(node, (ast.FunctionDef, ast.ClassDef))
        }
        assert spec.entrypoint in top_defs, (
            f"{pid}: entrypoint {spec.entrypoint!r} missing from starter_code ({top_defs})"
        )

    assert missing == [], f"Missing Fast Track ProblemSpecs: {missing}"
    assert len(list_problem_spec_ids()) >= 93


ADAPTER_REFERENCE_SOLUTIONS: dict[str, str] = {
    # unordered_nested_list
    "arrays_hashing_group_anagrams": """
from collections import defaultdict
def group_anagrams(strs):
    groups = defaultdict(list)
    for s in strs:
        groups[tuple(sorted(s))].append(s)
    return list(groups.values())
""",
    # in_place
    "arrays_hashing_rotate_image": """
def rotate(matrix):
    n = len(matrix)
    for i in range(n):
        for j in range(i + 1, n):
            matrix[i][j], matrix[j][i] = matrix[j][i], matrix[i][j]
    for row in matrix:
        row.reverse()
""",
    # float_close
    "recursion_power_x_n": """
def my_pow(x, n):
    if n < 0:
        x = 1 / x
        n = -n
    res = 1.0
    while n:
        if n & 1:
            res *= x
        x *= x
        n >>= 1
    return res
""",
    # palindrome_len
    "dynamic_programming_longest_palindromic_substring": """
def longest_palindrome(s):
    best = ""
    for i in range(len(s)):
        for l, r in ((i, i), (i, i + 1)):
            while l >= 0 and r < len(s) and s[l] == s[r]:
                if r - l + 1 > len(best):
                    best = s[l : r + 1]
                l -= 1
                r += 1
    return best
""",
    # topo_order
    "graphs_course_schedule_ii": """
from collections import deque
def find_order(num_courses, prerequisites):
    adj = [[] for _ in range(num_courses)]
    indeg = [0] * num_courses
    for a, b in prerequisites:
        adj[b].append(a)
        indeg[a] += 1
    q = deque(i for i in range(num_courses) if indeg[i] == 0)
    out = []
    while q:
        u = q.popleft()
        out.append(u)
        for v in adj[u]:
            indeg[v] -= 1
            if indeg[v] == 0:
                q.append(v)
    return out if len(out) == num_courses else []
""",
    # alien_order
    "graphs_alien_dictionary": """
from collections import deque
def alien_order(words):
    adj = {ch: set() for w in words for ch in w}
    indeg = {ch: 0 for ch in adj}
    for w1, w2 in zip(words, words[1:]):
        if len(w1) > len(w2) and w1.startswith(w2):
            return ""
        for c1, c2 in zip(w1, w2):
            if c1 != c2:
                if c2 not in adj[c1]:
                    adj[c1].add(c2)
                    indeg[c2] += 1
                break
    q = deque(c for c, d in indeg.items() if d == 0)
    out = []
    while q:
        u = q.popleft()
        out.append(u)
        for v in adj[u]:
            indeg[v] -= 1
            if indeg[v] == 0:
                q.append(v)
    return "".join(out) if len(out) == len(adj) else ""
""",
    "trees_construct_from_preorder_inorder": """
def build_tree(preorder, inorder):
    idx = {v: i for i, v in enumerate(inorder)}
    p = 0
    def helper(lo, hi):
        nonlocal p
        if lo > hi:
            return None
        val = preorder[p]
        p += 1
        node = TreeNode(val)
        mid = idx[val]
        node.left = helper(lo, mid - 1)
        node.right = helper(mid + 1, hi)
        return node
    return helper(0, len(inorder) - 1)
""",
    # tree_lca_bst
    "trees_lowest_common_ancestor_bst": """
def lowest_common_ancestor(root, p, q):
    cur = root
    while cur:
        if p.val < cur.val and q.val < cur.val:
            cur = cur.left
        elif p.val > cur.val and q.val > cur.val:
            cur = cur.right
        else:
            return cur
    return None
""",
    # tree_codec
    "trees_serialize_deserialize": """
from collections import deque
class Codec:
    def serialize(self, root):
        if not root:
            return ""
        out = []
        q = deque([root])
        while q:
            node = q.popleft()
            if node is None:
                out.append("#")
            else:
                out.append(str(node.val))
                q.append(node.left)
                q.append(node.right)
        return ",".join(out)

    def deserialize(self, data):
        if not data:
            return None
        vals = data.split(",")
        root = TreeNode(int(vals[0]))
        q = deque([root])
        i = 1
        while q and i < len(vals):
            node = q.popleft()
            if vals[i] != "#":
                node.left = TreeNode(int(vals[i]))
                q.append(node.left)
            i += 1
            if i < len(vals) and vals[i] != "#":
                node.right = TreeNode(int(vals[i]))
                q.append(node.right)
            i += 1
        return root
""",
    "linked_lists_reverse": """
def reverse_list(head):
    prev, cur = None, head
    while cur:
        nxt = cur.next
        cur.next = prev
        prev = cur
        cur = nxt
    return prev
""",
    # linked_list_cycle
    "two_pointers_linked_list_cycle": """
def has_cycle(head):
    slow = fast = head
    while fast and fast.next:
        slow = slow.next
        fast = fast.next.next
        if slow is fast:
            return True
    return False
""",
    # linked_list_k_merge
    "heaps_merge_k_sorted_lists": """
import heapq
def merge_k_lists(lists):
    heap = []
    for idx, node in enumerate(lists):
        if node:
            heapq.heappush(heap, (node.val, idx, node))
    dummy = cur = ListNode(0)
    while heap:
        _, idx, node = heapq.heappop(heap)
        cur.next = node
        cur = cur.next
        if node.next:
            heapq.heappush(heap, (node.next.val, idx, node.next))
    return dummy.next
""",
    # linked_list_reorder
    "linked_lists_reorder": """
def reorder_list(head):
    if not head or not head.next:
        return
    slow = fast = head
    while fast.next and fast.next.next:
        slow = slow.next
        fast = fast.next.next
    prev, cur = None, slow.next
    slow.next = None
    while cur:
        nxt = cur.next
        cur.next = prev
        prev = cur
        cur = nxt
    first, second = head, prev
    while second:
        t1, t2 = first.next, second.next
        first.next = second
        second.next = t1
        first, second = t1, t2
""",
    # linked_list_copy_random
    "linked_lists_copy_random_pointer": """
def copy_random_list(head):
    if not head:
        return None
    mapping = {}
    cur = head
    while cur:
        mapping[cur] = Node(cur.val)
        cur = cur.next
    cur = head
    while cur:
        mapping[cur].next = mapping.get(cur.next)
        mapping[cur].random = mapping.get(cur.random)
        cur = cur.next
    return mapping[head]
""",
    # graph_clone
    "graphs_clone_graph": """
def clone_graph(node):
    if not node:
        return None
    cloned = {}
    def dfs(u):
        if u in cloned:
            return cloned[u]
        copy = Node(u.val)
        cloned[u] = copy
        copy.neighbors = [dfs(nb) for nb in u.neighbors]
        return copy
    return dfs(node)
""",
    # unordered_list (with ordered inner rows)
    "graphs_accounts_merge": """
from collections import defaultdict
def accounts_merge(accounts):
    parent = {}
    email_to_name = {}
    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x
    for acc in accounts:
        name = acc[0]
        first = acc[1]
        for em in acc[1:]:
            if em not in parent:
                parent[em] = em
            email_to_name[em] = name
            parent[find(em)] = find(first)
    groups = defaultdict(list)
    for em in parent:
        groups[find(em)].append(em)
    return [[email_to_name[root]] + sorted(emails) for root, emails in groups.items()]
""",
    # Adapter: stateful_class for MedianFinder
    "heaps_find_median_data_stream": """
import heapq
class MedianFinder:
    def __init__(self):
        self.small = []
        self.large = []

    def add_num(self, num: int) -> None:
        heapq.heappush(self.small, -num)
        heapq.heappush(self.large, -heapq.heappop(self.small))
        if len(self.large) > len(self.small):
            heapq.heappush(self.small, -heapq.heappop(self.large))

    def find_median(self) -> float:
        if len(self.small) > len(self.large):
            return float(-self.small[0])
        return (-self.small[0] + self.large[0]) / 2.0
""",
}


@pytest.mark.asyncio
@pytest.mark.parametrize("quest_id", sorted(ADAPTER_REFERENCE_SOLUTIONS.keys()))
async def test_all_runner_adapters_execute_and_pass(quest_id: str):
    """Every newly added runner adapter passes a real Python 3 reference solution."""
    res = await run_solution_code(quest_id, ADAPTER_REFERENCE_SOLUTIONS[quest_id])
    assert res.mode == "curated_suite"
    assert res.passed is True, (
        f"{quest_id} failed: cases={res.cases} stderr={res.stderr}"
    )
    assert res.passed_count == res.total_count
    assert res.total_count >= 4


@pytest.mark.asyncio
async def test_solution_api_returns_examples_constraints_starter_and_saved_flag(
    tmp_path: Path,
):
    """GET /api/solutions/{id} returns problem_examples, problem_constraints, starter_code, and has_saved_solution."""
    app = create_app(
        db_path=tmp_path / "sol_meta.db",
        solutions_dir=tmp_path / "solutions",
        csrf_token="meta-csrf",
        allow_test_host=True,
    )
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://127.0.0.1:8000"
        ) as client:
            headers = {
                "X-Coach-Token": "meta-csrf",
                "Origin": "http://127.0.0.1:8000",
            }
            # Before any file is saved on disk -> has_saved_solution is False
            r1 = await client.get("/api/solutions/arrays_hashing_two_sum")
            assert r1.status_code == 200
            d1 = r1.json()
            assert d1["has_saved_solution"] is False
            assert len(d1["problem_examples"]) >= 1
            assert len(d1["problem_constraints"]) >= 1
            assert "def two_sum" in d1["starter_code"]
            assert d1["starter_code"] in d1["content"]

            # Save a real solution -> has_saved_solution flips to True, starter_code stays clean
            saved_code = "def two_sum(nums, target):\n    return [0, 1]\n"
            put_r = await client.put(
                "/api/solutions/arrays_hashing_two_sum",
                json={"content": saved_code},
                headers={**headers, "If-Match": d1["etag"]},
            )
            assert put_r.status_code == 200

            r2 = await client.get("/api/solutions/arrays_hashing_two_sum")
            assert r2.status_code == 200
            d2 = r2.json()
            assert d2["has_saved_solution"] is True
            assert d2["content"] == saved_code
            assert "raise NotImplementedError" in d2["starter_code"]
