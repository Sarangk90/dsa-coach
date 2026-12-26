"""The card that a learner sees after a session (pure, zero I/O).

Every sentence comes from stored evidence. The model writes no part of it.
"""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass
from datetime import date

from ..storage.models import Attempt
from .credit import POINTS

# The words for each part of a problem, in every text for the learner.
LABELS = {
    "approach": "the approach",
    "why": "why it works",
    "edge_cases": "the edge cases",
    "complexity": "the time and space cost",
    "code": "the code",
}
_DONE = {
    "approach": "Identified the approach",
    "why": "Explained why it works",
    "edge_cases": "Handled the edge cases",
    "complexity": "Analyzed the complexity",
}


@dataclass(frozen=True)
class ResultCard:
    headline: str
    done: list[str]
    note: str
    next_step: str


def _when(due: date | None, today: date) -> str:
    days = (due - today).days if due else 0
    if days <= 0:
        return "now"
    return "tomorrow" if days == 1 else f"in {days} days"


def build_card(
    *,
    title: str,
    attempt: Attempt,
    points: Collection[str],
    status: str,
    credit: str | None,
    missed: bool,
    state_before: str,
    state: str,
    has_tests: bool,
    due: date | None,
    today: date,
    used_solution_before: bool,
    back_after_break: bool,
    released: bool,
) -> ResultCard | None:
    """Describe a result. ``None`` if there is nothing to celebrate or repeat.

    With ``released=False`` the Explained label is off. Then no text uses the
    explanation points, because their accuracy is not checked yet.
    """
    if status == "nothing" or credit == "self_reported":
        return None
    known = [p for p in POINTS if p in points] if released else []
    missing = [p for p in POINTS if p not in known]
    passed = attempt.passed_at is not None
    done = [_DONE[p] for p in known] + (["Passed all the tests"] if passed else [])
    when = _when(due, today)

    if status == "saved":
        headline = f"Good progress on {title}."
        if known:
            next_step = f"Still open: {', '.join(LABELS[p] for p in missing)}."
            if has_tests:
                next_step += " Passing the tests is also enough."
        elif released:
            tests = "get the tests to pass, or " if has_tests else ""
            next_step = f"Next, {tests}explain your idea."
        else:
            next_step = "Next, get the tests to pass." if has_tests else ""
    elif missed:
        headline = "You found something worth practising."
        target = missing[0] if known and missing else None
        if target is None and has_tests and attempt.draft_code and not passed:
            target = "code"
        next_step = f"We'll revisit it {when}."
        if target:
            next_step = f"Next, work on {LABELS[target]}. {next_step}"
    elif state == "interview_ready" != state_before:
        headline = f"You recalled {title} on your own after a break!"
        next_step = f"Next review {when}."
    elif credit in ("explained", "both") and released:
        headline = f"You understood {title}!"
        next_step = f"Next, recall it on your own {when}."
        if state == "explained" and has_tests:
            next_step = "Next, implement it in the editor."
    elif credit in ("coded", "both"):
        headline = f"You solved {title} on your own!"
        next_step = f"Next review {when}."
        if released and state == "coded":
            next_step = "Next, explain it in your own words."
    elif credit == "explained" or (not released and not passed):
        headline = "Your explanation is saved."
        next_step = f"Next, recall it on your own {when}."
    else:
        headline = "You learned a new approach!"
        next_step = f"Next, try it on your own {when}."

    note = ""
    if back_after_break:
        note = "Good to see you again."
    elif used_solution_before:
        note = "Last time you used a solution. This time you did it alone."
    return ResultCard(headline, done, note, next_step)
