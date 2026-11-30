"""Tests for dsa_coach/notes/context.py"""

from unittest.mock import MagicMock

from dsa_coach.notes.context import load_pattern_learning_context
from dsa_coach.storage.models import ConceptUnderstanding


def _concept(concept: str, understood: bool) -> ConceptUnderstanding:
    return ConceptUnderstanding(
        id=f"default_graphs_{concept}",
        user_id="default",
        pattern_id="graphs",
        concept=concept,
        understood=understood,
    )


def test_load_pattern_context_structure():
    db = MagicMock()
    db.get_pattern_concepts.return_value = [
        _concept("BFS", True),
        _concept("DFS", False),
    ]
    db.get_pattern_mistakes.return_value = [
        {
            "mistake_type": "off_by_one",
            "description": "forgot -1 in range",
            "lesson_learned": "check loop bounds",
            "recurrence_count": 2,
        }
    ]
    db.get_teaching_history.return_value = [{"concept": "BFS", "explanation_count": 3}]

    ctx = load_pattern_learning_context(db, "default", "graphs")

    assert "BFS" in ctx["solid_concepts"]
    assert "DFS" in ctx["shaky_concepts"]
    assert len(ctx["mistakes"]) == 1
    assert ctx["mistakes"][0]["recurrence"] == 2
    assert ctx["mistakes"][0]["type"] == "off_by_one"
    assert len(ctx["teaching_history"]) == 1
    assert ctx["teaching_history"][0]["times"] == 3

    db.get_pattern_concepts.assert_called_once_with("default", "graphs")
    db.get_pattern_mistakes.assert_called_once_with("default", "graphs")
    db.get_teaching_history.assert_called_once_with("default", "graphs")


def test_load_pattern_context_empty():
    db = MagicMock()
    db.get_pattern_concepts.return_value = []
    db.get_pattern_mistakes.return_value = []
    db.get_teaching_history.return_value = []

    ctx = load_pattern_learning_context(db, "default", "graphs")

    assert ctx == {
        "solid_concepts": [],
        "shaky_concepts": [],
        "mistakes": [],
        "teaching_history": [],
    }


def test_load_pattern_context_only_queries_given_pattern():
    """Verify no cross-pattern data leaks."""
    db = MagicMock()
    db.get_pattern_concepts.return_value = []
    db.get_pattern_mistakes.return_value = []
    db.get_teaching_history.return_value = []

    load_pattern_learning_context(db, "default", "sliding_window")

    db.get_pattern_concepts.assert_called_with("default", "sliding_window")
    db.get_pattern_mistakes.assert_called_with("default", "sliding_window")
    db.get_teaching_history.assert_called_with("default", "sliding_window")
