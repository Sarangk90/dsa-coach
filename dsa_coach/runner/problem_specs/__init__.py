"""Curated ProblemSpec registry (summary, examples, constraints, starter signature, adapter, test cases)."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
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
    - ``"unordered_list"``: compare sorted 1D lists
    - ``"unordered_nested_list"``: compare sorted list of lists/strings
    - ``"in_place"``: call ``entrypoint(*args)`` and compare mutated ``args[0]``
    - ``"float_close"``: compare float within ``1e-4``
    - ``"palindrome_len"``: verify returned palindrome substring of ``args[0]`` matches expected length
    - ``"topo_order"``: verify returned topological ordering of ``(n, prereqs)``
    - ``"alien_order"``: verify returned alien dictionary ordering for ``words``
    - ``"tree_function"``: convert first arg (level-order list) to ``TreeNode``
    - ``"tree_return_function"``: serialize returned ``TreeNode`` to trimmed level-order list
    - ``"tree_lca_bst"``: build BST, locate nodes ``p`` and ``q`` by value, compare returned node val
    - ``"tree_codec"``: round-trip ``Codec().deserialize(Codec().serialize(root))``
    - ``"linked_list_return"``: convert list args to ``ListNode``, serialize returned ``ListNode``
    - ``"linked_list_cycle"``: build linked list with cycle at ``pos``, call ``entrypoint(head)``
    - ``"linked_list_k_merge"``: convert list-of-lists to list of ``ListNode``, serialize returned list
    - ``"linked_list_reorder"``: mutate ``head`` in-place, serialize resulting ``ListNode``
    - ``"linked_list_copy_random"``: build ``Node(val, next, random)``, verify deep copy & structure
    - ``"graph_clone"``: build ``Node(val, neighbors)``, verify deep copy & adjacency structure
    - ``"stateful_class"``: instantiate ``entrypoint(*init_args)`` and replay ops
    """

    problem_id: str
    summary: str
    entrypoint: str
    adapter: str
    starter_code: str
    cases: list[ProblemTestCase] = field(default_factory=list)
    examples: list[str] = field(default_factory=list)
    constraints: list[str] = field(default_factory=list)


from .slice1 import SLICE1_SPECS  # noqa: E402


def _load_json_specs() -> dict[str, ProblemSpec]:
    """Load additional curated ProblemSpecs from ``problem_specs/data/*.json``."""
    data_dir = Path(__file__).parent / "data"
    if not data_dir.exists():
        return {}
    loaded: dict[str, ProblemSpec] = {}
    for path in sorted(data_dir.glob("*.json")):
        raw_items = json.loads(path.read_text(encoding="utf-8"))
        for item in raw_items:
            cases = [
                ProblemTestCase(
                    name=str(tc["name"]),
                    args=list(tc["args"]),
                    expected=tc["expected"],
                    hidden=bool(tc.get("hidden", False)),
                )
                for tc in item.get("cases", [])
            ]
            spec = ProblemSpec(
                problem_id=str(item["problem_id"]),
                summary=str(item["summary"]),
                entrypoint=str(item["entrypoint"]),
                adapter=str(item["adapter"]),
                starter_code=str(item["starter_code"]),
                cases=cases,
                examples=[str(e) for e in item.get("examples", [])],
                constraints=[str(c) for c in item.get("constraints", [])],
            )
            loaded[spec.problem_id] = spec
    return loaded


_ALL_SPECS: dict[str, ProblemSpec] = {s.problem_id: s for s in SLICE1_SPECS}
_ALL_SPECS.update(_load_json_specs())


def get_problem_spec(problem_id: str) -> ProblemSpec | None:
    """Return the curated ProblemSpec for ``problem_id``, or None if unauthored."""
    return _ALL_SPECS.get(problem_id)


def list_problem_spec_ids() -> list[str]:
    """Return sorted canonical problem IDs that have curated test suites."""
    return sorted(_ALL_SPECS.keys())
