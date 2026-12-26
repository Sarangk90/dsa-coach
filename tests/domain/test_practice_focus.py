"""The sentence that says what to practise next in a pattern."""

from datetime import datetime, timedelta

import pytest

from dsa_coach.domain.credit import POINTS, is_alone_after_help
from dsa_coach.domain.practice_focus import PracticeResult, practise_next
from dsa_coach.storage.models import Attempt

NOW = datetime(2026, 3, 20, 9)
ALL = frozenset(POINTS)
NO_EDGE = ALL - {"edge_cases"}
WELL = "You explain this pattern well. Try an unsolved problem next."


def results(*known) -> list[PracticeResult]:
    """Newest first, one day apart."""
    return [
        PracticeResult(at=NOW - timedelta(days=i), known=frozenset(k))
        for i, k in enumerate(known)
    ]


def leave_out(label: str) -> str:
    return f"You often leave out {label}. Practise that next."


@pytest.mark.parametrize(
    ("known", "text"),
    [
        ([], None),
        ([NO_EDGE], None),  # one attempt is not "often"
        ([NO_EDGE, NO_EDGE], leave_out("the edge cases")),
        ([NO_EDGE, ALL, ALL], None),  # missing once
        ([NO_EDGE, ALL, NO_EDGE], leave_out("the edge cases")),
        ([set(), set()], leave_out("the approach")),  # a tie: the first point
        ([{"approach"}, {"approach", "why"}], leave_out("the edge cases")),
        ([ALL] * 5 + [NO_EDGE] * 5, WELL),  # only the last 5 count
        ([ALL, ALL], WELL),
    ],
)
def test_sentence(known, text):
    assert practise_next(results(*known), None, has_unsolved=True) == text


def test_nothing_left_to_solve():
    assert practise_next(results(ALL, ALL), None, has_unsolved=False) is None


def test_only_a_recent_mistake_is_named():
    looked_at = results(NO_EDGE, NO_EDGE)

    def text(at: datetime, known=looked_at) -> str | None:
        mistake = {"description": "Forgot the empty list", "logged_at": at.isoformat()}
        return practise_next(known, mistake, has_unsolved=True)

    base = leave_out("the edge cases")
    assert text(NOW) == f"{base} Last mistake: Forgot the empty list."
    assert text(NOW - timedelta(days=2)) == base
    assert text(NOW, results(ALL, ALL)) == WELL


def attempt(day: int, *, passed=None, points=(), shown=None, alone=True) -> Attempt:
    at = NOW + timedelta(days=day)
    return Attempt(
        id=str(day),
        quest_id="q",
        source="fast_track",
        kind="practice",
        passed_at=at if passed else None,
        passed_independent=alone if passed else None,
        explanation={
            p: {"message_id": "m", "at": at.isoformat(), "independent": alone}
            for p in points
        },
        solutions_shown=[{"kind": shown, "at": at.isoformat()}] if shown else [],
    )


@pytest.mark.parametrize(
    ("attempts", "with_label", "without"),
    [
        ([attempt(1, passed=True)], False, False),
        ([attempt(1, shown="code"), attempt(2, passed=True)], True, True),
        ([attempt(1, shown="code", passed=True)], False, False),
        ([attempt(2, shown="code"), attempt(1, passed=True)], False, False),
        ([attempt(1, shown="code"), attempt(2, passed=True, alone=False)], False, False),
        ([attempt(1, shown="saved_solution"), attempt(2, passed=True)], False, False),
        ([attempt(1, shown="code"), attempt(2, points=POINTS)], True, False),
        ([attempt(1, shown="code"), attempt(2, points=["why"])], False, False),
        (  # explained alone before the help and again after it
            [attempt(0, points=POINTS), attempt(1, shown="code"), attempt(2, points=POINTS)],
            True,
            False,
        ),
    ],
)  # fmt: skip
def test_alone_after_help(attempts, with_label, without):
    assert is_alone_after_help(attempts, explained_released=True) is with_label
    assert is_alone_after_help(attempts, explained_released=False) is without
