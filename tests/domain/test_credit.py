"""Evidence and credit rules (pure)."""

from datetime import datetime, timedelta

import pytest

from dsa_coach.domain.credit import (
    EVIDENCE_WEIGHT,
    POINTS,
    attempt_credit,
    code_digest,
    has_partial_work,
    is_changed_code,
    is_independent,
    problem_state,
)
from dsa_coach.storage.models import Attempt, PracticeEvent, QuestCompletion

STARTER = '''def two_sum(nums, target):
    """Return the two indices."""
    pass
'''
SOLUTION = '''def two_sum(nums, target):
    """Return the two indices."""
    seen = {}
    for i, n in enumerate(nums):
        if target - n in seen:
            return [seen[target - n], i]
        seen[n] = i
'''


def day(n, *, hour=9, minute=0):
    return datetime(2026, 3, 1, hour, minute) + timedelta(days=n - 1)


def attempt(
    *,
    kind="practice",
    points=(),
    assisted_points=(),
    passed=None,
    shown=(),
    at=None,
    draft=None,
):
    at = at or day(1)
    explanation = {
        p: {"message_id": "m", "at": at.isoformat(), "independent": True}
        for p in points
    } | {
        p: {"message_id": "m", "at": at.isoformat(), "independent": False}
        for p in assisted_points
    }
    return Attempt(
        id=f"{kind}-{at.isoformat()}-{len(points)}-{passed}",
        quest_id="q",
        source="fast_track",
        kind=kind,
        started_at=at,
        explanation=explanation,
        solutions_shown=[
            {"kind": kind_, "at": at.isoformat(), "digest": None} for kind_ in shown
        ],
        passed_at=at if passed is not None else None,
        passed_independent=passed,
        draft_code=draft or (SOLUTION if passed is not None else None),
    )


def event(n, *, credit=None, attempt_id=None, blind=None, **changes):
    return PracticeEvent(
        id=f"e{n}{credit}",
        quest_id="q",
        pattern_id="p",
        event_type="review" if n > 1 else "solve",
        event_date=day(n),
        credit=credit,
        attempt_id=attempt_id or ("a" if credit else None),
        was_blind=blind,
        **changes,
    )


def completion(**changes):
    fields = {"id": "c", "quest_id": "q", "pattern_id": "p", "completed_at": day(1)}
    return QuestCompletion(**{**fields, **changes})


@pytest.mark.parametrize(
    "shown, at, expected",
    [
        ([], day(1), True),
        ([day(1)], day(1, hour=10), False),
        ([day(1, hour=10)], day(1), True),  # shown later
        ([day(1, hour=23, minute=50)], day(2, hour=0, minute=10), True),
    ],
)
def test_independence(shown, at, expected):
    assert is_independent(at, shown) is expected


def test_solution_alone_is_not_progress():  # C2
    result = problem_state([attempt(shown=["algorithm"])], [], None)
    assert (result.state, result.evidence, result.solved) == ("to_do", "none", False)


def test_partial_practice_needs_only_the_missing_points():  # C4
    first = attempt(points=["approach", "why"], at=day(1))
    second = attempt(points=["edge_cases", "complexity"], at=day(4))
    assert attempt_credit(first, []) is None
    assert attempt_credit(second, [first]) == "explained"


def test_practice_that_adds_no_missing_point_is_not_a_new_proof():
    known = attempt(points=POINTS, at=day(1))
    again = attempt(points=["why"], at=day(4))
    assert attempt_credit(again, [known]) is None


def test_one_point_in_a_review_is_not_a_recall():  # C4
    known = attempt(points=POINTS, at=day(1))
    review = attempt(kind="review", points=["why"], at=day(8))
    assert attempt_credit(review, [known]) is None


@pytest.mark.parametrize(
    "work, expected",
    [
        ({"passed": True}, "coded"),
        ({"points": POINTS}, "explained"),
        ({"points": POINTS, "passed": True}, "both"),
        ({"passed": False}, "learning"),
        ({"assisted_points": POINTS}, "learning"),
        ({"points": POINTS[:3], "assisted_points": POINTS[3:]}, "learning"),
        ({"points": POINTS[:3]}, None),
        ({"draft": SOLUTION}, None),
        ({"shown": ["code"]}, None),
    ],
)
def test_credit_of_one_attempt(work, expected):
    assert attempt_credit(attempt(**work), []) == expected


def test_partial_work():
    assert has_partial_work(attempt(points=["why"]))
    assert has_partial_work(attempt(draft=SOLUTION))
    assert not has_partial_work(attempt(shown=["code"]))
    state = problem_state([attempt(points=["why"])], [], None)
    assert (state.state, state.evidence, state.points) == (
        "learning",
        "partial",
        ("why",),
    )
    assert EVIDENCE_WEIGHT["partial"] == 0


def test_unchanged_saved_solution_is_not_work():  # C6
    assert is_changed_code(SOLUTION, STARTER, set())
    assert not is_changed_code(SOLUTION, STARTER, {code_digest(SOLUTION)})
    assert not is_changed_code(STARTER, STARTER, set())
    assert not is_changed_code("def solve(:", STARTER, set())


@pytest.mark.parametrize(
    "cosmetic",
    [
        "# a comment\n" + SOLUTION,
        SOLUTION.replace("Return the two indices.", "Other words."),
        SOLUTION + "\nprint(two_sum([1, 2], 3))\n",
        "from typing import List\n" + SOLUTION,
    ],
)
def test_cosmetic_changes_do_not_make_a_shown_solution_new(cosmetic):
    assert not is_changed_code(cosmetic, STARTER, {code_digest(SOLUTION)})


@pytest.mark.parametrize(
    "code", ["", "# only a comment\n", "x\0y", "class A:\n    pass"]
)
def test_empty_or_broken_code_is_not_work(code):
    assert not is_changed_code(code, None, set())


def test_a_function_body_without_a_def_is_work():
    # The runner wraps a loose body in the expected function.
    body = "seen = {}\nfor n in nums:\n    seen[n] = 1\nreturn seen"
    assert is_changed_code(body, STARTER, set())


def test_the_explained_label_is_off_until_the_app_turns_it_on():  # C7
    a = attempt(points=POINTS, passed=True)
    assert problem_state([a], [], None).state == "coded"
    assert problem_state([a], [], None, explained_released=True).state == "verified"


def test_unreleased_explanations_stay_out_of_percentages():  # C7
    for a in (attempt(points=POINTS), attempt(assisted_points=POINTS)):
        hidden = problem_state([a], [], None, explained_released=False)
        assert (hidden.state, EVIDENCE_WEIGHT[hidden.evidence]) == ("learning", 0)
    shown = problem_state([attempt(points=POINTS)], [], None, explained_released=True)
    assert (shown.state, shown.evidence) == ("explained", "explained")


def example(gap_day):
    """Day 1 solution, day 2 explained, day 4 coded, then a blind review."""
    return [
        attempt(shown=["algorithm"], at=day(1)),
        attempt(points=POINTS, at=day(2)),
        attempt(passed=True, at=day(4)),
        attempt(kind="review", passed=True, at=day(gap_day)),
    ], [
        event(2, credit="explained"),
        event(4, credit="coded"),
        event(gap_day, credit="coded", blind=True),
    ]


@pytest.mark.parametrize(
    "gap_day, expected",
    [(10, "interview_ready"), (9, "interview_ready"), (8, "verified")],
)
def test_interview_ready_needs_five_days(gap_day, expected):
    attempts, events = example(gap_day)
    state = problem_state(attempts, events, completion(), explained_released=True)
    assert state.state == expected


@pytest.mark.parametrize(
    "change", [{"was_blind": False}, {"success": False}, {"credit": "learning"}]
)
def test_interview_ready_needs_a_blind_independent_pass(change):
    attempts, events = example(10)
    events[-1] = events[-1].model_copy(update=change)
    state = problem_state(attempts, events, completion(), explained_released=True)
    assert state.state == "verified"


def test_a_claim_does_not_break_the_gap():
    attempts, events = example(10)
    events.insert(2, event(8, credit="self_reported"))
    state = problem_state(attempts, events, completion(), explained_released=True)
    assert state.state == "interview_ready"


def test_the_proofs_must_be_older_than_the_blind_review():
    review = attempt(kind="review", points=POINTS, passed=True, at=day(10))
    events = [event(1), event(10, credit="both", blind=True)]
    state = problem_state([review], events, completion(), explained_released=True)
    assert state.state == "verified"


@pytest.mark.parametrize(
    "events, hints, evidence",
    [
        ([event(1)], 0, "legacy"),
        ([], 0, "legacy"),
        ([event(1, assistance_tracked=True)], 0, "legacy"),
        ([event(1, assistance_tracked=True, hints_used=2)], 2, "legacy_assisted"),
        ([event(1, hints_used=1)], 1, "legacy_assisted"),
    ],
)
def test_earlier_solve_is_learning_with_unknown_evidence(events, hints, evidence):
    state = problem_state([], events, completion(hints_used=hints))
    assert (state.state, state.evidence) == ("learning", evidence)
    assert state.solved and state.earlier_solve


def test_a_claim_on_an_earlier_solve_keeps_its_weight():
    claim = event(5, credit="self_reported")
    for events in ([event(1), claim], [claim]):  # with and without an old event
        state = problem_state([], events, completion())
        assert (state.evidence, state.earlier_solve) == ("legacy", True)
        assert EVIDENCE_WEIGHT[state.evidence] == 0.65


def test_a_claim_on_a_new_problem_is_solved_without_weight():
    events = [event(1, credit="self_reported")]
    state = problem_state([], events, completion())
    assert (state.state, state.evidence) == ("learning", "self_reported")
    assert state.solved and not state.earlier_solve


def test_a_missed_new_problem_is_not_an_earlier_solve():
    miss = event(1, attempt_id="a", success=False)
    state = problem_state([], [miss], completion(success=False))
    assert (state.state, state.solved, state.earlier_solve) == (
        "learning",
        False,
        False,
    )


def test_a_miss_without_an_attempt_does_not_invent_an_earlier_solve():
    events = [event(1, credit="self_reported"), event(3, success=False)]
    state = problem_state([], events, completion())
    assert not state.earlier_solve and state.evidence == "self_reported"
