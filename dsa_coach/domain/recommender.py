"""The next new problem for a learner (pure, zero I/O)."""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from collections.abc import Set as AbstractSet
from typing import Any

_LAST = 999


def next_problem(
    problems: Sequence[dict[str, Any]],
    patterns: Sequence[dict[str, Any]],
    solved: AbstractSet[str],
    tried: AbstractSet[str],
    *,
    source: str | None = None,
) -> dict[str, Any] | None:
    """Return the next problem of a track, or ``None`` when all are solved.

    ``problems`` holds every track in curriculum order, because a solve in one
    track also opens patterns in the other. ``source`` limits the answer to one
    track. ``tried`` problems were missed. They come back as reviews, so they
    are last here.
    """
    by_id: dict[str, dict[str, Any]] = {}
    for pattern in patterns:
        by_id.setdefault(pattern["pattern_id"], pattern)
    total = Counter(p["pattern_id"] for p in problems)
    done = Counter(p["pattern_id"] for p in problems if p["problem_id"] in solved)

    def is_open(pattern_id: str) -> bool:
        # A theory-only prerequisite has no problems, so it needs none.
        return pattern_id in by_id and all(
            done[needed] >= min(2, total[needed])
            for needed in by_id[pattern_id].get("prerequisites", [])
        )

    def rank(problem: dict[str, Any]) -> tuple:
        pattern_id = problem["pattern_id"]
        return (
            problem["problem_id"] in tried,
            problem["slice"] or _LAST,
            not done[pattern_id],
            by_id[pattern_id].get("sequence_order", _LAST),
        )

    # ``min`` keeps the first of equal problems, so curriculum order decides last.
    return min(
        (
            p
            for p in problems
            if p["problem_id"] not in solved
            and (source is None or p["source"] == source)
            and is_open(p["pattern_id"])
        ),
        key=rank,
        default=None,
    )
