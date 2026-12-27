"""Hardened local Python 3 subprocess runner for trusted developer code.

Security & reliability note:
This executes the local user's own Python code on their own machine (protected by
the API's 127.0.0.1 + Origin/Host + per-launch CSRF boundary). It is NOT a
multi-tenant untrusted sandbox, but it IS hardened for rock-solid local reliability:
- Process-group isolation (``start_new_session=True`` + ``os.killpg`` on timeout)
  so spawned child processes are also killed cleanly.
- Concurrent bounded pipe readers (``MAX_OUTPUT_BYTES = 16KB``) so infinite
  ``print()`` loops cannot hang or OOM the server.
- Stripped subprocess environment (API keys like ANTHROPIC_API_KEY / OPENAI_API_KEY
  are never exposed to user code; ``PYTHONNOUSERSITE=1``).
- Concurrency semaphore (``max 1`` active run) + POSIX CPU guard.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
import re
import signal
import sys
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from dsa_coach.remote import require_local

from .problem_specs import ProblemSpec, get_problem_spec, list_problem_spec_ids
from .snippets import normalized

MAX_OUTPUT_BYTES = 16 * 1024
DEFAULT_TIMEOUT_SECONDS = 2.0

_RUN_SEMAPHORE = asyncio.Semaphore(1)

_HARNESS_TEMPLATE = r"""
import __future__
import collections
import copy
import json
import sys
import traceback
from pathlib import Path

class TreeNode:
    def __init__(self, val=0, left=None, right=None):
        self.val = val
        self.left = left
        self.right = right

class ListNode:
    def __init__(self, val=0, next=None):
        self.val = val
        self.next = next

class Node:
    def __init__(self, val=0, neighbors=None, next=None, random=None):
        self.val = val
        self.neighbors = neighbors if neighbors is not None else []
        self.next = next
        self.random = random

def _build_tree(values):
    if not values or values[0] is None:
        return None
    root = TreeNode(values[0])
    q = collections.deque([root])
    idx = 1
    while q and idx < len(values):
        node = q.popleft()
        if idx < len(values) and values[idx] is not None:
            node.left = TreeNode(values[idx])
            q.append(node.left)
        idx += 1
        if idx < len(values) and values[idx] is not None:
            node.right = TreeNode(values[idx])
            q.append(node.right)
        idx += 1
    return root

def _tree_to_list(root):
    if root is None:
        return []
    out = []
    q = collections.deque([root])
    while q:
        node = q.popleft()
        if node is None:
            out.append(None)
        else:
            out.append(node.val)
            q.append(node.left)
            q.append(node.right)
    while out and out[-1] is None:
        out.pop()
    return out

def _find_tree_node(root, val):
    if root is None:
        return None
    if root.val == val:
        return root
    return _find_tree_node(root.left, val) or _find_tree_node(root.right, val)

def _build_list(values):
    dummy = ListNode(0)
    cur = dummy
    for v in values:
        cur.next = ListNode(v)
        cur = cur.next
    return dummy.next

def _list_to_array(head, limit=10000):
    out = []
    cur = head
    steps = 0
    while cur is not None and steps < limit:
        out.append(cur.val)
        cur = cur.next
        steps += 1
    return out

def _build_cycle_list(values, pos):
    if not values:
        return None
    nodes = [ListNode(v) for v in values]
    for i in range(len(nodes) - 1):
        nodes[i].next = nodes[i + 1]
    if pos is not None and 0 <= pos < len(nodes):
        nodes[-1].next = nodes[pos]
    return nodes[0]

def _build_random_list(pairs):
    if not pairs:
        return None
    nodes = [Node(val=p[0]) for p in pairs]
    for i in range(len(nodes) - 1):
        nodes[i].next = nodes[i + 1]
    for i, p in enumerate(pairs):
        if p[1] is not None:
            nodes[i].random = nodes[p[1]]
    return nodes[0]

def _verify_random_copy(orig, cloned, pairs):
    if orig is None:
        return cloned is None
    orig_ids = set()
    cur = orig
    while cur is not None:
        orig_ids.add(id(cur))
        cur = cur.next
    cloned_nodes = []
    cur = cloned
    while cur is not None and len(cloned_nodes) <= len(pairs) + 1:
        if id(cur) in orig_ids:
            return False
        cloned_nodes.append(cur)
        cur = cur.next
    if len(cloned_nodes) != len(pairs):
        return False
    idx_map = {id(n): i for i, n in enumerate(cloned_nodes)}
    for i, (val, r_idx) in enumerate(pairs):
        if cloned_nodes[i].val != val:
            return False
        got_r = idx_map.get(id(cloned_nodes[i].random)) if cloned_nodes[i].random is not None else None
        if got_r != r_idx:
            return False
    return True

def _build_graph(adj):
    if not adj:
        return None
    nodes = [Node(val=i + 1) for i in range(len(adj))]
    for i, nbrs in enumerate(adj):
        nodes[i].neighbors = [nodes[n - 1] for n in nbrs]
    return nodes[0]

def _verify_graph_clone(orig, cloned, adj):
    if not adj:
        return cloned is None
    if cloned is None:
        return False
    orig_ids = set()
    stack = [orig]
    while stack:
        n = stack.pop()
        if id(n) in orig_ids:
            continue
        orig_ids.add(id(n))
        stack.extend(n.neighbors)
    seen = {}
    stack = [cloned]
    while stack:
        n = stack.pop()
        if id(n) in orig_ids:
            return False
        if n.val in seen:
            continue
        seen[n.val] = sorted(nb.val for nb in n.neighbors)
        stack.extend(n.neighbors)
    expected_map = {i + 1: sorted(nbrs) for i, nbrs in enumerate(adj)}
    return seen == expected_map

def _norm_nested(items):
    normed = []
    for x in items:
        if isinstance(x, list):
            try:
                normed.append(sorted(x))
            except TypeError:
                normed.append(list(x))
        else:
            normed.append(x)
    try:
        return sorted(normed)
    except TypeError:
        return sorted(normed, key=repr)

def _verify_topo(n, prereqs, order, expected_possible):
    if not expected_possible:
        return order == []
    if not isinstance(order, list) or len(order) != n or set(order) != set(range(n)):
        return False
    pos = {course: i for i, course in enumerate(order)}
    return all(pos[b] < pos[a] for a, b in prereqs)

def _verify_alien(words, order, expected_possible):
    if not expected_possible:
        return order == ""
    chars = set("".join(words))
    if not isinstance(order, str) or len(order) != len(chars) or set(order) != chars:
        return False
    rank = {ch: i for i, ch in enumerate(order)}
    for w1, w2 in zip(words, words[1:]):
        for c1, c2 in zip(w1, w2):
            if c1 != c2:
                if rank[c1] > rank[c2]:
                    return False
                break
        else:
            if len(w1) > len(w2):
                return False
    return True

def _apply_posix_limits():
    try:
        import resource
        resource.setrlimit(resource.RLIMIT_CPU, (4, 4))
    except Exception:
        pass

def _main():
    _apply_posix_limits()
    spec_path = Path(sys.argv[1])
    user_path = Path(sys.argv[2])
    result_path = Path(sys.argv[3])

    spec = json.loads(spec_path.read_text(encoding="utf-8"))
    source = user_path.read_text(encoding="utf-8")

    ns = {
        "__name__": "__dsa_coach_user__",
        "TreeNode": TreeNode,
        "ListNode": ListNode,
        "Node": Node,
    }
    try:
        source, path, note = prepare(source, spec)
        replay = Replay(str(user_path), source)
        if not path:
            ns["__name__"] = "__main__"
            if spec.get("trace"):
                sys.settrace(replay.capture)
        compiled = compile(source, str(user_path), "exec", flags=__future__.annotations.compiler_flag)
        exec(compiled, ns)
        sys.settrace(None)
        if not path:
            result_path.write_text(json.dumps({"script": True, "steps":replay.steps}),encoding="utf-8")
            return
        entry_name = spec["entrypoint"]
        adapter = spec["adapter"]
        if path.startswith("Solution."):
            method=path.split(".")[1]
            def target(*args):
                return getattr(ns["Solution"](), method)(*args)
        else:
            target = ns[path]
    except Exception:
        sys.settrace(None)
        traceback.print_exc()
        result_path.write_text(json.dumps({"compile_error": True, "cases": []}), encoding="utf-8")
        return

    outcomes = []
    selected=[]
    selected_case=""
    captured_failure=False
    for tc in spec["cases"]:
        name = tc["name"]
        raw_args = copy.deepcopy(tc["args"])
        expected = tc["expected"]
        hidden = bool(tc.get("hidden", False))
        preview = repr(raw_args[0] if len(raw_args) == 1 else tuple(raw_args))[:140]
        capture=spec.get("trace") and not hidden and not captured_failure
        if capture:
            replay.steps=[]
            sys.settrace(replay.capture)
        try:
            if adapter == "function":
                actual = target(*raw_args)
                passed = actual == expected
            elif adapter == "unordered_list":
                actual = target(*raw_args)
                passed = isinstance(actual, list) and sorted(actual) == sorted(expected)
            elif adapter == "unordered_nested_list":
                actual = target(*raw_args)
                passed = isinstance(actual, list) and _norm_nested(actual) == _norm_nested(expected)
            elif adapter == "in_place":
                target(*raw_args)
                actual = raw_args[0]
                passed = actual == expected
            elif adapter == "float_close":
                actual = target(*raw_args)
                passed = isinstance(actual, (int, float)) and abs(float(actual) - float(expected)) <= 1e-4
            elif adapter == "palindrome_len":
                actual = target(*raw_args)
                s_in = raw_args[0]
                passed = (
                    isinstance(actual, str)
                    and len(actual) == expected
                    and actual == actual[::-1]
                    and actual in s_in
                )
            elif adapter == "topo_order":
                actual = target(*raw_args)
                passed = _verify_topo(raw_args[0], raw_args[1], actual, bool(expected))
            elif adapter == "alien_order":
                actual = target(*raw_args)
                passed = _verify_alien(raw_args[0], actual, bool(expected))
            elif adapter == "tree_function":
                root = _build_tree(raw_args[0])
                actual = target(root, *raw_args[1:])
                passed = actual == expected
            elif adapter == "tree_return_function":
                res_root = target(*raw_args)
                actual = _tree_to_list(res_root)
                passed = actual == expected
            elif adapter == "tree_lca_bst":
                root = _build_tree(raw_args[0])
                p_node = _find_tree_node(root, raw_args[1])
                q_node = _find_tree_node(root, raw_args[2])
                res_node = target(root, p_node, q_node)
                actual = res_node.val if res_node is not None else None
                passed = actual == expected
            elif adapter == "tree_codec":
                codec = target()
                root = _build_tree(raw_args[0])
                ser = codec.serialize(root)
                deser = codec.deserialize(ser)
                actual = _tree_to_list(deser)
                passed = actual == expected
            elif adapter == "linked_list_return":
                built = [_build_list(a) if isinstance(a, list) else a for a in raw_args]
                res_head = target(*built)
                actual = _list_to_array(res_head)
                passed = actual == expected
            elif adapter == "linked_list_cycle":
                head = _build_cycle_list(raw_args[0], raw_args[1])
                actual = target(head)
                passed = actual == expected
            elif adapter == "linked_list_k_merge":
                lists_in = [_build_list(lst) for lst in raw_args[0]]
                res_head = target(lists_in)
                actual = _list_to_array(res_head)
                passed = actual == expected
            elif adapter == "linked_list_reorder":
                head = _build_list(raw_args[0])
                target(head)
                actual = _list_to_array(head)
                passed = actual == expected
            elif adapter == "linked_list_copy_random":
                head = _build_random_list(raw_args[0])
                cloned = target(head)
                passed = _verify_random_copy(head, cloned, raw_args[0])
                actual = "deep_copy_ok" if passed else "mismatch"
            elif adapter == "graph_clone":
                start = _build_graph(raw_args[0])
                cloned = target(start)
                passed = _verify_graph_clone(start, cloned, raw_args[0])
                actual = "deep_copy_ok" if passed else "mismatch"
            elif adapter == "stateful_class":
                ops, op_args = raw_args
                actual = []
                obj = None
                for op, a in zip(ops, op_args):
                    if op == entry_name:
                        obj = target(*a)
                        actual.append(None)
                    else:
                        actual.append(getattr(obj, op)(*a))
                passed = actual == expected
            else:
                raise ValueError(f"Unknown adapter: {adapter}")

            outcomes.append({
                "name": name,
                "passed": bool(passed),
                "input_preview": "(hidden test)" if hidden else preview,
                "expected": "(hidden)" if hidden else repr(expected)[:140],
                "actual": repr(actual)[:140],
                "error": None,
                "hidden": hidden,
            })
        except Exception as exc:
            outcomes.append({
                "name": name,
                "passed": False,
                "input_preview": "(hidden test)" if hidden else preview,
                "expected": "(hidden)" if hidden else repr(expected)[:140],
                "actual": "",
                "error": f"{type(exc).__name__}: {exc}",
                "hidden": hidden,
            })

        finally:
            sys.settrace(None)

        if capture and replay.steps and (not selected or not outcomes[-1]["passed"]):
            selected=replay.steps
            captured_failure=not outcomes[-1]["passed"]
            selected_case=("Failing case · " if captured_failure else "Visible case · ")+name

    result_path.write_text(json.dumps({"compile_error": False, "cases": outcomes,"note":note,"steps":selected,"case":selected_case}), encoding="utf-8")

if __name__ == "__main__":
    _main()
"""


@dataclass
class TestCaseOutcome:
    name: str
    passed: bool
    input_preview: str
    expected: str
    actual: str
    error: str | None = None
    hidden: bool = False


@dataclass
class RunResult:
    quest_id: str
    mode: str  # "curated_suite" | "script_only"
    passed: bool
    timed_out: bool
    duration_ms: int
    passed_count: int
    total_count: int
    cases: list[TestCaseOutcome] = field(default_factory=list)
    stdout: str = ""
    stderr: str = ""
    notice: str | None = None
    trace: dict[str, Any] | None = None


def _build_safe_env() -> dict[str, str]:
    """Build a stripped subprocess environment without API keys or user site packages."""
    env: dict[str, str] = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "PYTHONNOUSERSITE": "1",
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONIOENCODING": "utf-8",
    }
    for safe_key in ("LANG", "LC_ALL", "TMPDIR"):
        if safe_key in os.environ:
            env[safe_key] = os.environ[safe_key]
    return env


async def _read_bounded(stream: asyncio.StreamReader | None, limit: int) -> bytes:
    """Drain a subprocess pipe concurrently while storing at most ``limit`` bytes."""
    if stream is None:
        return b""
    chunks: list[bytes] = []
    stored = 0
    truncated = False
    while True:
        chunk = await stream.read(4096)
        if not chunk:
            break
        remaining = limit - stored
        if remaining > 0:
            take = chunk[:remaining]
            chunks.append(take)
            stored += len(take)
            if len(chunk) > remaining:
                truncated = True
        else:
            truncated = True
    data = b"".join(chunks)
    if truncated:
        data += b"\n... [output truncated at 16KB]"
    return data


def _kill_process_group(proc: asyncio.subprocess.Process) -> None:
    """Kill the entire spawned process group cleanly."""
    if proc.pid is None:
        return
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    except Exception:
        with contextlib.suppress(ProcessLookupError):
            proc.kill()


async def _exec_subprocess(
    cmd: list[str], cwd: Path, timeout_seconds: float
) -> tuple[int, bool, str, str, int]:
    """Run ``cmd`` in a new process group with bounded pipes and hard timeout."""
    started = time.monotonic()
    proc = await asyncio.create_subprocess_exec(
        *cmd,
        cwd=str(cwd),
        env=_build_safe_env(),
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        start_new_session=True,
    )

    stdout_task = asyncio.create_task(_read_bounded(proc.stdout, MAX_OUTPUT_BYTES))
    stderr_task = asyncio.create_task(_read_bounded(proc.stderr, MAX_OUTPUT_BYTES))

    timed_out = False
    returncode = -9
    try:
        try:
            returncode = await asyncio.wait_for(proc.wait(), timeout=timeout_seconds)
        except TimeoutError:
            timed_out = True
            _kill_process_group(proc)
            with contextlib.suppress(Exception):
                await asyncio.wait_for(proc.wait(), timeout=1.0)
            returncode = -9

        # Ensure no surviving grandchildren remain in the process group even after normal exit.
        _kill_process_group(proc)
        stdout_bytes = await stdout_task
        stderr_bytes = await stderr_task
    except BaseException:
        _kill_process_group(proc)
        for task in (stdout_task, stderr_task):
            if not task.done():
                task.cancel()
        with contextlib.suppress(Exception):
            await asyncio.gather(stdout_task, stderr_task, return_exceptions=True)
        with contextlib.suppress(Exception):
            await asyncio.wait_for(proc.wait(), timeout=1.0)
        raise

    duration_ms = int((time.monotonic() - started) * 1000)

    return (
        returncode,
        timed_out,
        stdout_bytes.decode("utf-8", errors="replace"),
        stderr_bytes.decode("utf-8", errors="replace"),
        duration_ms,
    )


def _serialize_spec(spec: ProblemSpec) -> dict[str, Any]:
    return {
        "problem_id": spec.problem_id,
        "starter_code": spec.starter_code,
        "entrypoint": spec.entrypoint,
        "adapter": spec.adapter,
        "cases": [
            {
                "name": c.name,
                "args": c.args,
                "expected": c.expected,
                "hidden": c.hidden,
            }
            for c in spec.cases
        ],
    }


def _matching_suite(code: str) -> ProblemSpec | None:
    """Infer one unambiguous curriculum entry point from a definitions-only snippet."""
    if re.search(r"^(?!class |def |import |from |#|@)\S", code, re.MULTILINE):
        return None
    names = {
        normalized(n)
        for n in re.findall(r"^[ \t]*(?:def|class) +([a-zA-Z_]\w*)", code, re.MULTILINE)
    }
    matches = [
        s
        for pid in list_problem_spec_ids()
        if (s := get_problem_spec(pid)) and normalized(s.entrypoint) in names
    ]
    return matches[0] if len(matches) == 1 else None


async def run_solution_code(
    quest_id: str,
    code: str,
    *,
    trace: bool = False,
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
) -> RunResult:
    """Execute user Python code against curated ProblemSpec tests or as a standalone script."""
    require_local("You can run code")
    spec = (
        _matching_suite(code) if quest_id == "scratch" else get_problem_spec(quest_id)
    )

    async with _RUN_SEMAPHORE:
        with tempfile.TemporaryDirectory(prefix="dsa_coach_run_") as tmp_dir_str:
            tmp_dir = Path(tmp_dir_str)
            user_path = tmp_dir / "solution.py"
            user_path.write_text(code, encoding="utf-8")

            if spec is None and not trace:
                (
                    returncode,
                    timed_out,
                    stdout,
                    stderr,
                    duration_ms,
                ) = await _exec_subprocess(
                    [sys.executable, "-I", str(user_path)],
                    cwd=tmp_dir,
                    timeout_seconds=timeout_seconds,
                )
                return RunResult(
                    quest_id=quest_id,
                    mode="script_only",
                    passed=(returncode == 0 and not timed_out),
                    timed_out=timed_out,
                    duration_ms=duration_ms,
                    passed_count=0,
                    total_count=0,
                    cases=[],
                    stdout=stdout,
                    stderr=stderr,
                    notice=(
                        "Script finished · Add a call or print to see output"
                        if returncode == 0 and not stdout
                        else "Ran script (no curated test suite yet)"
                    )
                    if quest_id == "scratch"
                    else "Ran script (no curated test suite yet)",
                )

            spec_path = tmp_dir / "spec.json"
            harness_path = tmp_dir / "harness.py"
            result_path = tmp_dir / "result.json"

            config = _serialize_spec(spec) if spec else {}
            config["trace"] = trace
            spec_path.write_text(json.dumps(config), encoding="utf-8")
            helpers = (
                Path(__file__).with_name("snippets.py").read_text(encoding="utf-8")
            )
            harness_path.write_text(
                helpers + "\n" + _HARNESS_TEMPLATE, encoding="utf-8"
            )

            returncode, timed_out, stdout, stderr, duration_ms = await _exec_subprocess(
                [
                    sys.executable,
                    "-I",
                    str(harness_path),
                    str(spec_path),
                    str(user_path),
                    str(result_path),
                ],
                cwd=tmp_dir,
                timeout_seconds=timeout_seconds,
            )

            if timed_out:
                return RunResult(
                    quest_id=quest_id,
                    mode="curated_suite",
                    passed=False,
                    timed_out=True,
                    duration_ms=duration_ms,
                    passed_count=0,
                    total_count=len(spec.cases) if spec else 0,
                    cases=[],
                    stdout=stdout,
                    stderr=stderr
                    or f"Execution timed out after {timeout_seconds:.1f}s.",
                )

            if not result_path.exists():
                return RunResult(
                    quest_id=quest_id,
                    mode="curated_suite",
                    passed=False,
                    timed_out=False,
                    duration_ms=duration_ms,
                    passed_count=0,
                    total_count=len(spec.cases) if spec else 0,
                    cases=[],
                    stdout=stdout,
                    stderr=stderr or f"Process exited with code {returncode}",
                )

            payload = json.loads(result_path.read_text(encoding="utf-8"))
            replay = None
            if steps := payload.get("steps"):
                replay = {
                    "kind": "array",
                    "title": "Execution replay",
                    "subtitle": (
                        "Your script" if payload.get("script") else payload["case"]
                    )
                    + " · Up to 60 steps · First 30 items",
                    "steps": steps,
                }
            if payload.get("script") or spec is None:
                return RunResult(
                    quest_id=quest_id,
                    mode="script_only",
                    passed=not payload.get("compile_error"),
                    timed_out=False,
                    duration_ms=duration_ms,
                    passed_count=0,
                    total_count=0,
                    stdout=stdout,
                    stderr=stderr,
                    trace=replay,
                    notice=f"Script only · Define {spec.entrypoint} to run the test suite."
                    if spec
                    else "Script only · No problem tests",
                )
            cases = [
                TestCaseOutcome(
                    name=c["name"],
                    passed=bool(c["passed"]),
                    input_preview=c["input_preview"],
                    expected=c["expected"],
                    actual=c["actual"],
                    error=c.get("error"),
                    hidden=bool(c.get("hidden", False)),
                )
                for c in payload.get("cases", [])
            ]
            passed_count = sum(1 for c in cases if c.passed)
            total_count = len(cases) if cases else len(spec.cases)
            all_passed = (
                not payload.get("compile_error")
                and total_count > 0
                and passed_count == total_count
            )
            return RunResult(
                quest_id=quest_id,
                mode="curated_suite",
                passed=all_passed,
                timed_out=False,
                duration_ms=duration_ms,
                passed_count=passed_count,
                total_count=total_count,
                cases=cases,
                trace=replay,
                notice=f"Matched {spec.entrypoint} · Local tests only"
                if quest_id == "scratch"
                else payload.get("note"),
                stdout=stdout,
                stderr=stderr,
            )
