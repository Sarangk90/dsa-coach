"""One order for the next new problem."""

import pytest

from dsa_coach.curriculum import get_curriculum, load_all_problems
from dsa_coach.domain.recommender import next_problem

ALL = load_all_problems()


def suggest(track: str, solved=(), tried=()):
    found = next_problem(
        ALL, get_curriculum(track), set(solved), set(tried), source=track
    )
    return found and found["problem_name"]


def problem(name: str, pattern: str, slice_: int = 1, source: str = "t") -> dict:
    return {
        "problem_id": name,
        "problem_name": name,
        "pattern_id": pattern,
        "slice": slice_,
        "source": source,
    }


@pytest.mark.parametrize(
    ("track", "first"),
    [("fast_track", "Two Sum"), ("neetcode_150", "Contains Duplicate")],
)
def test_first_problem_of_a_new_learner(track, first):
    assert suggest(track) == first


@pytest.mark.parametrize("track", ["fast_track", "neetcode_150"])
def test_every_problem_is_reached(track):
    problems = [p["problem_id"] for p in ALL if p["source"] == track]
    solved: set[str] = set()
    for _ in problems:
        found = next_problem(ALL, get_curriculum(track), solved, set(), source=track)
        assert found is not None, f"stuck after {len(solved)}"
        solved.add(found["problem_id"])
    assert solved == set(problems)
    assert suggest(track, solved) is None


def test_a_missed_problem_comes_after_all_untried_ones():
    track = [p["problem_id"] for p in ALL if p["source"] == "fast_track"]
    first, last = track[0], track[-1]
    assert suggest("fast_track", tried=[first]) != "Two Sum"
    assert suggest("fast_track", set(track) - {first, last}, tried=[first]) != "Two Sum"
    assert suggest("fast_track", set(track) - {first}, tried=[first]) == "Two Sum"


def test_order_slice_then_started_then_sequence():
    patterns = [
        {"pattern_id": "b", "sequence_order": 2},
        {"pattern_id": "a", "sequence_order": 1},
        {"pattern_id": "locked", "sequence_order": 0, "prerequisites": ["b"]},
        {"pattern_id": "theory", "sequence_order": 9},
        {"pattern_id": "open", "sequence_order": 3, "prerequisites": ["theory"]},
    ]
    problems = [
        problem("locked1", "locked"),
        problem("a0", "a", 0),
        problem("b1", "b"),
        problem("b2", "b"),
        problem("b3", "b", 2),
        problem("a1", "a"),
        problem("open1", "open", 3),
    ]

    def names() -> list[str]:
        order: list[str] = []
        while found := next_problem(problems, patterns, set(order), set()):
            order.append(found["problem_id"])
        return order

    # Slice 0 is last. "a" is started first, then "b" opens "locked".
    assert names() == ["a1", "b1", "b2", "locked1", "b3", "open1", "a0"]
    # A started pattern goes before a pattern that comes earlier in the curriculum.
    found = next_problem(problems, patterns, {"b1"}, set())
    assert found is not None and found["problem_id"] == "b2"


def test_a_problem_solved_in_the_other_track_opens_a_pattern():
    patterns = [{"pattern_id": "next", "prerequisites": ["a"]}]
    problems = [
        problem("x1", "a", source="other"),
        problem("x2", "a", source="other"),
        problem("n1", "next"),
    ]
    assert next_problem(problems, patterns, {"x1"}, set(), source="t") is None
    found = next_problem(problems, patterns, {"x1", "x2"}, set(), source="t")
    assert found is not None and found["problem_id"] == "n1"
