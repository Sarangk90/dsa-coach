"""Curated ProblemSpec registry (summary, starter signature, adapter, test cases)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class ProblemTestCase:
    """Single deterministic test case for a ProblemSpec."""

    name: str
    args: list[Any]
    expected: Any
    hidden: bool = False


@dataclass(frozen=True)
class ProblemSpec:
    """Authoritative local execution spec for a curriculum problem.

    ``adapter`` selects how the harness invokes user code:
    - ``"function"``: call ``entrypoint(*args)`` and compare with ``==``
    - ``"unordered_list"``: call ``entrypoint(*args)`` and compare sorted lists
    - ``"tree_function"``: convert first arg (level-order list) to ``TreeNode``
    - ``"stateful_class"``: instantiate ``entrypoint(*init_args)`` and replay ops
    """

    problem_id: str
    summary: str
    entrypoint: str
    adapter: str
    starter_code: str
    cases: list[ProblemTestCase] = field(default_factory=list)


from .slice1 import SLICE1_SPECS  # noqa: E402

_ALL_SPECS: dict[str, ProblemSpec] = {s.problem_id: s for s in SLICE1_SPECS}


def get_problem_spec(problem_id: str) -> ProblemSpec | None:
    """Return the curated ProblemSpec for ``problem_id``, or None if unauthored."""
    return _ALL_SPECS.get(problem_id)


def list_problem_spec_ids() -> list[str]:
    """Return sorted canonical problem IDs that have curated test suites."""
    return sorted(_ALL_SPECS.keys())
