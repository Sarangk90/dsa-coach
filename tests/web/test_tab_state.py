"""Tests for dashboard tab-state normalization (refresh persistence)."""

from dsa_coach.web.data import normalize_tab

_LABELS = ["Command Center", "Practice Matrix", "Pattern Notes"]


def test_valid_tab_is_preserved():
    assert normalize_tab("Practice Matrix", _LABELS) == "Practice Matrix"


def test_missing_tab_falls_back_to_first():
    assert normalize_tab(None, _LABELS) == "Command Center"


def test_unknown_tab_falls_back_to_first():
    assert normalize_tab("Bogus", _LABELS) == "Command Center"


def test_explicit_default_is_honored():
    assert normalize_tab(None, _LABELS, default="Pattern Notes") == "Pattern Notes"


def test_default_must_also_be_valid():
    # An invalid explicit default still resolves to the first label.
    assert normalize_tab("nope", _LABELS, default="also-bad") == "Command Center"
