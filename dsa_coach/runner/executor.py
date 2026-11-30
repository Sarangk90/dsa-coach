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
import signal
import sys
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .problem_specs import ProblemSpec, get_problem_spec

MAX_OUTPUT_BYTES = 16 * 1024
DEFAULT_TIMEOUT_SECONDS = 2.0

_RUN_SEMAPHORE = asyncio.Semaphore(1)

_HARNESS_TEMPLATE = r"""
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

def _build_tree(values):
    if not values:
        return None
    if values[0] is None:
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

    ns = {"__name__": "__dsa_coach_user__", "TreeNode": TreeNode}
    try:
        compiled = compile(source, str(user_path), "exec")
        exec(compiled, ns)
    except Exception:
        traceback.print_exc()
        result_path.write_text(json.dumps({"compile_error": True, "cases": []}), encoding="utf-8")
        return

    entry_name = spec["entrypoint"]
    adapter = spec["adapter"]
    target = ns.get(entry_name)
    if target is None:
        msg = f"Expected `{entry_name}` to be defined in your solution."
        print(msg, file=sys.stderr)
        result_path.write_text(
            json.dumps({"compile_error": True, "cases": [], "error": msg}),
            encoding="utf-8",
        )
        return

    outcomes = []
    for tc in spec["cases"]:
        name = tc["name"]
        raw_args = copy.deepcopy(tc["args"])
        expected = tc["expected"]
        hidden = bool(tc.get("hidden", False))
        preview = repr(raw_args[0] if len(raw_args) == 1 else tuple(raw_args))[:140]
        try:
            if adapter == "function":
                actual = target(*raw_args)
                passed = actual == expected
            elif adapter == "unordered_list":
                actual = target(*raw_args)
                passed = isinstance(actual, list) and sorted(actual) == sorted(expected)
            elif adapter == "tree_function":
                root = _build_tree(raw_args[0])
                actual = target(root, *raw_args[1:])
                passed = actual == expected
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

    result_path.write_text(json.dumps({"compile_error": False, "cases": outcomes}), encoding="utf-8")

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


async def run_solution_code(
    quest_id: str,
    code: str,
    *,
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
) -> RunResult:
    """Execute user Python code against curated ProblemSpec tests or as a standalone script."""
    spec = get_problem_spec(quest_id)

    async with _RUN_SEMAPHORE:
        with tempfile.TemporaryDirectory(prefix="dsa_coach_run_") as tmp_dir_str:
            tmp_dir = Path(tmp_dir_str)
            user_path = tmp_dir / "solution.py"
            user_path.write_text(code, encoding="utf-8")

            if spec is None:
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
                    notice="Ran script (no curated test suite yet)",
                )

            spec_path = tmp_dir / "spec.json"
            harness_path = tmp_dir / "harness.py"
            result_path = tmp_dir / "result.json"

            spec_path.write_text(json.dumps(_serialize_spec(spec)), encoding="utf-8")
            harness_path.write_text(_HARNESS_TEMPLATE, encoding="utf-8")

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
                    total_count=len(spec.cases),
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
                    total_count=len(spec.cases),
                    cases=[],
                    stdout=stdout,
                    stderr=stderr or f"Process exited with code {returncode}",
                )

            payload = json.loads(result_path.read_text(encoding="utf-8"))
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
                stdout=stdout,
                stderr=stderr,
            )
