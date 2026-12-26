"""What to practise next in a pattern (pure, zero I/O)."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from .credit import POINTS
from .result_card import LABELS

LOOK_BACK = 5
OFTEN = 2


@dataclass(frozen=True)
class PracticeResult:
    """The explanation points that were known when an attempt finished."""

    at: datetime
    known: frozenset[str]


def practise_next(
    results: Sequence[PracticeResult],
    latest_mistake: dict[str, Any] | None,
    *,
    has_unsolved: bool,
) -> str | None:
    """Name the point that is missing most often. ``results`` are newest first."""
    recent = results[:LOOK_BACK]
    if len(recent) < OFTEN:
        return None
    missing = {p: sum(p not in r.known for r in recent) for p in POINTS}
    point = max(POINTS, key=lambda p: missing[p])  # on a tie, the first point
    if missing[point] >= OFTEN:
        text = f"You often leave out {LABELS[point]}. Practise that next."
        if latest_mistake and (
            datetime.fromisoformat(latest_mistake["logged_at"]) > recent[-1].at
        ):
            text += f" Last mistake: {latest_mistake['description'].rstrip('. ')}."
        return text
    if has_unsolved and not any(missing.values()):
        return "You explain this pattern well. Try an unsolved problem next."
    return None
