"""The result card says only what the stored evidence shows."""

import re
from datetime import date, datetime, timedelta
from itertools import combinations, product

import pytest

from dsa_coach.domain.credit import POINTS
from dsa_coach.domain.result_card import LABELS, build_card
from dsa_coach.storage.models import Attempt

TODAY = date(2026, 3, 10)
AT = datetime(2026, 3, 10, 9)
TESTS = "Passed all the tests"
EXPLAINED = [
    "Identified the approach",
    "Explained why it works",
    "Handled the edge cases",
    "Analyzed the complexity",
]


def card(*, points=(), ran=False, passed=False, days=1, **changes):
    attempt = Attempt(
        id="a",
        quest_id="q",
        source="fast_track",
        kind="practice",
        draft_code="code" if ran or passed else None,
        passed_at=AT if passed else None,
    )
    values = {
        "title": "Two Sum",
        "status": "recorded",
        "credit": None,
        "missed": False,
        "state_before": "learning",
        "state": "learning",
        "has_tests": True,
        "used_solution_before": False,
        "back_after_break": False,
        "released": True,
    }
    return build_card(
        attempt=attempt,
        points=set(points),
        due=TODAY + timedelta(days=days),
        today=TODAY,
        **(values | changes),
    )


def saved(**changes):
    return card(status="saved", **changes)


MISS = "You found something worth practising."
PROGRESS = "Good progress on Two Sum."


@pytest.mark.parametrize(
    ("shown", "headline", "done", "next_step"),
    [
        (
            card(missed=True, points=["approach"]),
            MISS,
            EXPLAINED[:1],
            "Next, work on why it works. We'll revisit it tomorrow.",
        ),
        (
            card(missed=True, ran=True),
            MISS,
            [],
            "Next, work on the code. We'll revisit it tomorrow.",
        ),
        (card(missed=True), MISS, [], "We'll revisit it tomorrow."),
        (
            card(missed=True, points=POINTS),
            MISS,
            EXPLAINED,
            "We'll revisit it tomorrow.",
        ),
        (
            card(missed=True, ran=True, has_tests=False),
            MISS,
            [],
            "We'll revisit it tomorrow.",
        ),
        (
            card(credit="coded", passed=True, state="interview_ready", days=12),
            "You recalled Two Sum on your own after a break!",
            [TESTS],
            "Next review in 12 days.",
        ),
        (
            card(credit="explained", points=POINTS, state="explained"),
            "You understood Two Sum!",
            EXPLAINED,
            "Next, implement it in the editor.",
        ),
        (
            card(credit="explained", points=POINTS, state="explained", has_tests=False),
            "You understood Two Sum!",
            EXPLAINED,
            "Next, recall it on your own tomorrow.",
        ),
        (
            card(credit="both", points=POINTS, passed=True, state="verified"),
            "You understood Two Sum!",
            [*EXPLAINED, TESTS],
            "Next, recall it on your own tomorrow.",
        ),
        (
            card(credit="coded", passed=True, state="coded"),
            "You solved Two Sum on your own!",
            [TESTS],
            "Next, explain it in your own words.",
        ),
        (
            card(credit="coded", passed=True, state="verified", days=0),
            "You solved Two Sum on your own!",
            [TESTS],
            "Next review now.",
        ),
        (
            card(credit="learning", passed=True),
            "You learned a new approach!",
            [TESTS],
            "Next, try it on your own tomorrow.",
        ),
        (
            saved(points=["approach", "why"]),
            PROGRESS,
            EXPLAINED[:2],
            "Still open: the edge cases, the time and space cost. "
            "Passing the tests is also enough.",
        ),
        (
            saved(points=["approach", "why", "edge_cases"], has_tests=False),
            PROGRESS,
            EXPLAINED[:3],
            "Still open: the time and space cost.",
        ),
        (
            saved(ran=True),
            PROGRESS,
            [],
            "Next, get the tests to pass, or explain your idea.",
        ),
        (saved(ran=True, has_tests=False), PROGRESS, [], "Next, explain your idea."),
    ],
)
def test_each_result(shown, headline, done, next_step):
    assert (shown.headline, shown.done, shown.next_step) == (headline, done, next_step)
    assert shown.note == ""


def test_no_card_for_a_claim_or_for_nothing():
    assert card(credit="self_reported") is None
    assert card(status="nothing") is None


def test_interview_ready_is_new_only_once():
    ready = {"credit": "coded", "passed": True, "state": "interview_ready"}
    again = card(**ready, state_before="interview_ready")
    assert again.headline == "You solved Two Sum on your own!"


def test_notes():
    alone = {"credit": "coded", "passed": True, "state": "coded"}
    used = "Last time you used a solution. This time you did it alone."
    assert card(**alone, used_solution_before=True).note == used
    back = card(**alone, used_solution_before=True, back_after_break=True)
    assert back.note == "Good to see you again."


HIDDEN = {
    "explained": "Your explanation is saved.",
    "both": "You solved Two Sum on your own!",
    "coded": "You solved Two Sum on your own!",
}


@pytest.mark.parametrize("credit", HIDDEN)
def test_without_the_label_no_card_claims_understanding(credit):
    shown = card(
        credit=credit,
        points=POINTS if credit != "coded" else (),
        passed=credit != "explained",
        state="learning" if credit == "explained" else "coded",
        released=False,
    )
    assert shown.headline == HIDDEN[credit]
    assert shown.done == ([] if credit == "explained" else [TESTS])
    assert "explain" not in shown.next_step


def test_without_the_label_other_results():
    learned = card(credit="learning", points=POINTS, released=False)
    assert learned.headline == "Your explanation is saved."
    assert saved(points=["why"], released=False).next_step == (
        "Next, get the tests to pass."
    )
    assert saved(points=["why"], has_tests=False, released=False).next_step == ""
    missed = card(missed=True, points=["approach"], released=False)
    assert (missed.done, missed.next_step) == ([], "We'll revisit it tomorrow.")


def _all_cards():
    sets = [set(c) for n in range(5) for c in combinations(POINTS, n)]
    for points, tests, ran, passed, released in product(sets, *[(True, False)] * 4):
        if passed and not (tests and ran):
            continue
        kwargs = {
            "points": points,
            "has_tests": tests,
            "ran": ran,
            "passed": passed,
            "released": released,
        }
        full = len(points) == 4
        yield kwargs, card(missed=True, **kwargs)
        if full or passed:
            credit = ("both" if passed else "explained") if full else "coded"
            states = {
                "both": ("verified", "interview_ready"),
                "explained": ("explained", "verified", "interview_ready"),
                "coded": ("coded", "verified", "interview_ready"),
            }[credit]
            if not released:
                states = ("coded",) if passed else ("learning", "coded")
            for state in states:
                yield kwargs, card(credit=credit, state=state, **kwargs)
            yield kwargs, card(credit="learning", **kwargs)
        elif points or ran:
            yield kwargs, saved(**kwargs)


def test_no_card_asks_for_something_that_is_done_or_impossible():
    seen = 0
    for kwargs, shown in _all_cards():
        seen += 1
        parts = [shown.headline, *shown.done, shown.note, shown.next_step]
        text = " ".join(p for p in parts if p)
        assert not re.search(r"\d+ days away|None|\{|: \.|  ", text), (kwargs, text)
        if kwargs["passed"]:
            assert "implement it" not in text and "tests to pass" not in text, kwargs
        if len(kwargs["points"]) == 4:
            assert "explain it" not in text and "Still open" not in text, kwargs
        if not kwargs["has_tests"]:
            assert "tests" not in text and "implement" not in text, (kwargs, text)
        if not kwargs["released"]:
            assert not re.search("understood|Explained why|Identified|own words", text)
    assert seen > 300


def test_labels_cover_every_point():
    assert set(LABELS) == {*POINTS, "code"}
