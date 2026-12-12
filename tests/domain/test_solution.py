"""Tests for quest solution file creation."""

from __future__ import annotations

from pathlib import Path

from dsa_coach.solution import ensure_quest_solution_file


def test_ensure_quest_solution_file_creates_and_is_idempotent(tmp_path: Path):
    quest = {
        "title": "Two Sum",
        "pattern": "arrays_hashing",
        "difficulty": "easy",
        "link": "https://leetcode.com/problems/two-sum/",
    }

    filepath, existed = ensure_quest_solution_file(
        quest, "arrays_hashing_two_sum", solutions_dir=tmp_path
    )
    assert existed is False
    assert filepath.exists()
    assert filepath == tmp_path / "arrays_hashing" / "arrays_hashing_two_sum.py"
    content = filepath.read_text()
    assert "def two_sum" in content
    assert "Two Sum" in content

    # Second call preserves user edits and reports existed=True.
    filepath.write_text("# custom user edit\n")
    filepath2, existed2 = ensure_quest_solution_file(
        quest, "arrays_hashing_two_sum", solutions_dir=tmp_path
    )
    assert existed2 is True
    assert filepath2 == filepath
    assert filepath2.read_text() == "# custom user edit\n"


def test_ensure_quest_solution_file_uses_fallback_when_no_spec(tmp_path: Path):
    quest = {
        "title": "Custom Problem",
        "pattern": "graphs",
        "difficulty": "medium",
    }

    filepath, existed = ensure_quest_solution_file(
        quest, "graphs_custom_problem", solutions_dir=tmp_path
    )
    assert existed is False
    assert "# Your code here" in filepath.read_text()
