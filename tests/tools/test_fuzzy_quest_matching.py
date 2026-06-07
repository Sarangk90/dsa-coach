"""Tests for robust fuzzy quest lookup in _find_quest.

The fuzzy fallback must never resolve a specific alias to a less-specific
problem (e.g. "two_sum_ii" must NOT match "Two Sum"). It must also resolve
short human aliases that the old substring matcher missed.
"""

from dsa_coach.tools.quest_helpers import _find_quest


def test_exact_id_passthrough():
    """An exact curriculum problem_id resolves to itself."""
    quest = _find_quest("greedy_gas_station")
    assert quest is not None
    assert quest["id"] == "greedy_gas_station"


def test_alias_resolves_to_canonical_id():
    """A short alias resolves to the canonical curriculum id."""
    quest = _find_quest("course_schedule")
    assert quest is not None
    assert quest["id"] == "graphs_course_schedule"


def test_more_specific_alias_does_not_match_less_specific_problem():
    """'two_sum_ii' must resolve to Two Sum II, never to Two Sum."""
    quest = _find_quest("two_sum_ii")
    assert quest is not None
    assert quest["id"] == "two_pointers_two_sum_ii"


def test_less_specific_alias_prefers_most_specific_exact():
    """'two_sum' should resolve to the Two Sum problem (fewest extra tokens)."""
    quest = _find_quest("two_sum")
    assert quest is not None
    assert quest["id"] == "arrays_hashing_two_sum"


def test_spaced_alias_with_suffix_resolves_correctly():
    """A spaced alias with a distinguishing suffix keeps the suffix."""
    quest = _find_quest("course schedule ii")
    assert quest is not None
    assert quest["id"] == "graphs_course_schedule_ii"


def test_short_alias_previously_unfound_now_resolves():
    """Aliases the old substring matcher missed now resolve via tokens."""
    quest = _find_quest("validate_bst")
    assert quest is not None
    assert quest["id"] == "trees_validate_bst"


def test_unknown_alias_returns_none():
    """A query with a token in no problem returns None rather than a wrong match."""
    assert _find_quest("totally_unrelated_xyzzy") is None
