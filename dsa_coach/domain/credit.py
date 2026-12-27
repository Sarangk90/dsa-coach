"""Evidence and credit rules (pure, zero I/O).

Two proofs exist for a problem:

- **Explained**: approach, why it works, edge cases and complexity.
- **Coded**: the learner's code passed the curated tests.

A proof is independent if no solution was shown earlier on the same local day.
Questions and hints have no effect. States only go up; memory is separate.
"""

from __future__ import annotations

import ast
import hashlib
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime

from ..storage.models import Attempt, PracticeEvent, QuestCompletion

POINTS = ("approach", "why", "edge_cases", "complexity")
SOLUTION_KINDS = ("algorithm", "pseudocode", "code", "saved_solution", "walkthrough")
INDEPENDENT_CREDITS = frozenset({"explained", "coded", "both"})
INTERVIEW_READY_MIN_DAYS = 5
# Coach models that passed scripts/eval_explanations.py (gpt-6-sol: 2026-12-27).
# Run it again for a new coach model or changed instructions.
CHECKED_COACHES = frozenset({"gpt-6-sol"})
# The Explained label. coach.py turns it on at the start for a checked coach.
# When it is off, explanations move memory and dates, but no state or percentage.
EXPLAINED_RELEASED = False

# Best evidence first: on equal weights, the earlier key wins.
EVIDENCE_WEIGHT: dict[str, float] = {
    "interview_ready": 1.0,
    "verified": 0.9,
    "coded": 0.65,
    "explained": 0.65,
    "legacy": 0.65,
    "learning": 0.45,
    "legacy_assisted": 0.45,
    "partial": 0.0,
    "self_reported": 0.0,
    "none": 0.0,
}


@dataclass(frozen=True)
class ProblemState:
    """What the learner has shown for one problem."""

    state: str
    evidence: str
    solved: bool
    earlier_solve: bool
    points: tuple[str, ...]


TO_DO = ProblemState("to_do", "none", False, False, ())


# ==================== Independence and code ====================


def is_independent(at: datetime, solutions: Iterable[datetime]) -> bool:
    """False only if a solution was shown earlier on the same local day."""
    return not any(s < at and s.date() == at.date() for s in solutions)


def _is_docstring(stmt: ast.stmt) -> bool:
    return (
        isinstance(stmt, ast.Expr)
        and isinstance(stmt.value, ast.Constant)
        and isinstance(stmt.value.value, str)
    )


def is_stub(stmt: ast.stmt) -> bool:
    """True for a docstring, ``pass``, ``...`` or ``raise NotImplementedError``."""
    if isinstance(stmt, ast.Pass) or _is_docstring(stmt):
        return True
    if isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Constant):
        return stmt.value.value is Ellipsis
    if isinstance(stmt, ast.Raise) and stmt.exc is not None:
        exc = stmt.exc.func if isinstance(stmt.exc, ast.Call) else stmt.exc
        return isinstance(exc, ast.Name) and exc.id == "NotImplementedError"
    return False


def _parse(code: str) -> ast.Module | None:
    try:
        return ast.parse(code)
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return None


def has_implementation(code: str) -> bool:
    """True if the code parses and does more than an empty starter."""
    tree = _parse(code)
    if tree is None:
        return False
    functions = [
        node
        for node in ast.walk(tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    ]
    if functions:
        return any(not is_stub(stmt) for f in functions for stmt in f.body)
    # The runner also accepts a loose function body.
    empty = (ast.Import, ast.ImportFrom, ast.ClassDef)
    return any(not is_stub(s) and not isinstance(s, empty) for s in tree.body)


def code_digest(code: str) -> str | None:
    """Hash what the solution does; ``None`` if the code does not parse.

    Comments, docstrings, imports and calls around the solution do not count,
    so an added ``print`` does not make a shown solution new.
    """
    tree = _parse(code)
    if tree is None:
        return None
    definitions = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
    body = [s for s in tree.body if isinstance(s, definitions)] or tree.body
    module = ast.Module(body=list(body), type_ignores=[])
    for node in ast.walk(module):
        if isinstance(node, (ast.Module, *definitions)):
            if node.body and _is_docstring(node.body[0]):
                node.body = node.body[1:]
    return hashlib.sha256(ast.dump(module).encode()).hexdigest()


def is_changed_code(code: str, starter: str | None, shown_digests: set[str]) -> bool:
    """True if this is the learner's own work, not a starter or a shown solution."""
    if not has_implementation(code):
        return False
    digest = code_digest(code)
    return digest not in shown_digests and (
        starter is None or digest != code_digest(starter)
    )


# ==================== Evidence in one attempt ====================


def accept_points(
    attempt: Attempt,
    points: Iterable[str],
    *,
    message_id: str,
    at: datetime,
    independent: bool,
) -> Attempt:
    """Add explanation points. An independent point is never replaced."""
    explanation = dict(attempt.explanation)
    for point in points:
        known = explanation.get(point)
        if known is None or (independent and not known["independent"]):
            explanation[point] = {
                "message_id": message_id,
                "at": at.isoformat(),
                "independent": independent,
            }
    return attempt.model_copy(update={"explanation": explanation})


def accept_run(
    attempt: Attempt, code: str, *, passed: bool, at: datetime, independent: bool
) -> Attempt:
    """Keep the latest changed code. An independent pass is never replaced."""
    update: dict[str, object] = {"draft_code": code}
    if passed and (
        attempt.passed_at is None or (independent and not attempt.passed_independent)
    ):
        update |= {"passed_at": at, "passed_independent": independent}
    return attempt.model_copy(update=update)


def independent_points(attempt: Attempt) -> set[str]:
    return {p for p, e in attempt.explanation.items() if e["independent"]}


def known_points(attempt: Attempt, others: Sequence[Attempt]) -> set[str]:
    """Return the points that the learner need not explain again in this attempt.

    A practice attempt continues the unfinished explanation of earlier attempts.
    A review or a mock starts from zero, because it tests recall.
    """
    known = set(attempt.explanation)
    if attempt.kind == "practice":
        earlier = {p for other in others for p in independent_points(other)}
        if not earlier >= set(POINTS):
            known |= earlier
    return known


def as_of(attempt: Attempt, at: datetime) -> Attempt:
    """Return an attempt as it was at a time. Later proofs do not count."""
    explanation = {
        p: e
        for p, e in attempt.explanation.items()
        if datetime.fromisoformat(e["at"]) <= at
    }
    update: dict[str, object] = {"explanation": explanation}
    if attempt.passed_at and attempt.passed_at > at:
        update |= {"passed_at": None, "passed_independent": None}
    return attempt.model_copy(update=update)


def attempt_credit(attempt: Attempt, others: Sequence[Attempt]) -> str | None:
    """Return the credit that this attempt earns, or ``None``."""
    required = set(POINTS)
    own = independent_points(attempt)
    explained = own >= required
    if attempt.kind == "practice" and not explained:
        earlier = {p for other in others for p in independent_points(other)}
        explained = not earlier >= required and own | earlier >= required
    coded = bool(attempt.passed_independent)
    if explained and coded:
        return "both"
    if explained or coded:
        return "explained" if explained else "coded"
    # Some points alone and the others after a solution also complete the work.
    complete = bool(attempt.explanation) and known_points(attempt, others) >= required
    if attempt.passed_at or complete:
        return "learning"
    return None


def has_partial_work(attempt: Attempt) -> bool:
    """True after one accepted point or one run of changed code."""
    return bool(attempt.explanation) or attempt.draft_code is not None


# ==================== State of one problem ====================


def is_old_event(event: PracticeEvent) -> bool:
    """True for an event from before v11: its evidence is unknown."""
    return event.credit is None and event.attempt_id is None


def _explained_at(attempts: Sequence[Attempt]) -> datetime | None:
    """Return when the last missing point was shown independently."""
    first: dict[str, datetime] = {}
    for attempt in attempts:
        for point in independent_points(attempt):
            at = datetime.fromisoformat(attempt.explanation[point]["at"])
            first[point] = min(at, first.get(point, at))
    return max(first.values()) if first.keys() >= set(POINTS) else None


def is_alone_after_help(
    attempts: Sequence[Attempt], *, explained_released: bool
) -> bool:
    """True if a proof came on a later day than a solution that was shown."""
    helped = [
        datetime.fromisoformat(s["at"]).date()
        for a in attempts
        for s in a.solutions_shown
        if s["kind"] != "saved_solution"
    ]
    if not helped:
        return False
    proofs = [a.passed_at for a in attempts if a.passed_at and a.passed_independent]
    if explained_released:
        # Together, and each attempt alone: a repeat after the help also counts.
        complete = [_explained_at(attempts), *(_explained_at([a]) for a in attempts)]
        proofs += [at for at in complete if at]
    return any(at.date() > min(helped) for at in proofs)


def _recalled_after_a_break(
    events: Sequence[PracticeEvent], proofs: Sequence[datetime]
) -> bool:
    """True after a blind independent pass, 5 or more days after other practice."""
    proven = max(proofs)
    practice = [e for e in events if e.credit != "self_reported"]
    for i, event in enumerate(practice):
        if not (event.success and event.was_blind):
            continue
        if event.credit not in INDEPENDENT_CREDITS:
            continue
        previous = max([proven, *(e.event_date for e in practice[:i])]).date()
        if (event.event_date.date() - previous).days >= INTERVIEW_READY_MIN_DAYS:
            return True
    return False


def is_earlier_solve(
    events: Sequence[PracticeEvent], completion: QuestCompletion | None
) -> bool:
    """True if the problem was solved before attempts existed."""
    if completion is None or not completion.success:
        return False
    first = min((e.event_date for e in events), default=None)
    if any(is_old_event(e) and e.success for e in events):
        return True
    return first is None or completion.completed_at < first


def _earlier_evidence(
    events: Sequence[PracticeEvent], completion: QuestCompletion
) -> str:
    tracked = [e for e in events if is_old_event(e) and e.assistance_tracked]
    if any(e.success and e.hints_used == 0 for e in tracked):
        return "legacy"
    return "legacy_assisted" if tracked or completion.hints_used else "legacy"


def problem_state(
    attempts: Sequence[Attempt],
    events: Sequence[PracticeEvent],
    completion: QuestCompletion | None,
    *,
    explained_released: bool | None = None,
) -> ProblemState:
    """Return the learner state and the best evidence for one problem."""
    if explained_released is None:
        explained_released = EXPLAINED_RELEASED
    events = sorted(events, key=lambda e: e.event_date)
    passes = [a.passed_at for a in attempts if a.passed_at and a.passed_independent]
    coded_at = min(passes, default=None)
    explained_at = _explained_at(attempts) if explained_released else None
    earlier = is_earlier_solve(events, completion)
    partial = any(has_partial_work(a) for a in attempts)

    found = {"none"}
    if partial:
        found.add("partial")
    if any(e.credit == "self_reported" for e in events):
        found.add("self_reported")
    if any(
        a.passed_at or (explained_released and set(a.explanation) >= set(POINTS))
        for a in attempts
    ):
        found.add("learning")
    if earlier and completion is not None:
        found.add(_earlier_evidence(events, completion))

    state = "learning" if completion is not None or partial else "to_do"
    if explained_at and coded_at:
        ready = _recalled_after_a_break(events, (explained_at, coded_at))
        state = "interview_ready" if ready else "verified"
    elif explained_at or coded_at:
        state = "explained" if explained_at else "coded"
    if state not in ("to_do", "learning"):
        found.add(state)

    shown = {p for a in attempts for p in independent_points(a)}
    return ProblemState(
        state=state,
        evidence=next(key for key in EVIDENCE_WEIGHT if key in found),
        solved=completion is not None and completion.success,
        earlier_solve=earlier,
        points=tuple(p for p in POINTS if p in shown),
    )
