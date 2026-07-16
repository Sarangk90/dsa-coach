"""Tests for pure HTML tooltip builders behind the Practice Matrix hover feature.

These are plain string-building functions (no streamlit calls), so no Streamlit
mocking is needed here — see tests/web/test_dashboard.py for the wiring/integration
tests that check these are actually called from the matrix renderer.
"""

from __future__ import annotations

import re

from dsa_coach.web.matrix_tooltips import (
    TOOLTIP_CSS,
    event_cell_tooltip_html,
    mistake_lines_html,
    pattern_tooltip_html,
)


def _css_without_comments(css: str) -> str:
    """Strip /* ... */ comments so string checks aren't fooled by explanatory
    comments that mention the very thing being asserted against."""
    return re.sub(r"/\*.*?\*/", "", css, flags=re.DOTALL)


def test_mistake_lines_html_escapes_angle_brackets():
    """Regression test: real mistake descriptions in coach.db contain literal '<'/'>'
    (e.g. code snippets like 'r+i < rows or r+i >= 0'), which must not be interpreted
    as HTML tags inside the unsafe_allow_html-rendered tooltip."""
    mistakes = [
        {
            "mistake_type": "off_by_one",
            "description": "Used OR instead of AND in bounds check: (r+i < rows or r+i >= 0)",
            "lesson_learned": None,
            "recurrence_count": 1,
        }
    ]
    out = mistake_lines_html(mistakes)
    assert "&lt; rows" in out
    assert "&gt;= 0" in out
    # No raw '<'/'>' survives outside of the deliberate <div>/<span>/<br>/<b>/<i> tags
    # this function itself emits.
    stripped = out
    for tag in ("<div>", "</div>", "<br>", '<span class="dsa-tt-lesson">', "</span>"):
        stripped = stripped.replace(tag, "")
    assert "<" not in stripped
    assert ">" not in stripped


def test_mistake_lines_html_shows_lesson_and_recurrence():
    mistakes = [
        {
            "mistake_type": "logic",
            "description": "desc",
            "lesson_learned": "lesson",
            "recurrence_count": 3,
        }
    ]
    out = mistake_lines_html(mistakes)
    assert "[logic] desc" in out
    assert "lesson" in out
    assert "flagged 3x in this pattern" in out


def test_mistake_lines_html_hides_recurrence_note_when_count_is_one():
    mistakes = [
        {
            "mistake_type": "logic",
            "description": "desc",
            "lesson_learned": None,
            "recurrence_count": 1,
        }
    ]
    out = mistake_lines_html(mistakes)
    assert "flagged" not in out


def test_mistake_lines_html_empty_list_returns_empty_string():
    assert mistake_lines_html([]) == ""


def test_event_cell_tooltip_always_shows_hints_only_shows_time_when_present():
    """hints_used is NOT NULL DEFAULT 0 in the schema (0 = clean run, meaningful);
    time_minutes is frequently NULL and must only render when present."""
    event = {
        "event_type": "review",
        "success": True,
        "time_minutes": None,
        "hints_used": 0,
    }
    out = event_cell_tooltip_html(event, [])
    assert "Hints used: 0" in out
    assert "Time:" not in out

    event = {**event, "time_minutes": 12}
    out = event_cell_tooltip_html(event, [])
    assert "Time: 12m" in out


def test_event_cell_tooltip_shows_fail_icon_and_mistakes_section():
    event = {
        "event_type": "review",
        "success": False,
        "time_minutes": None,
        "hints_used": 1,
    }
    mistakes = [
        {
            "mistake_type": "logic",
            "description": "d",
            "lesson_learned": None,
            "recurrence_count": 1,
        }
    ]
    out = event_cell_tooltip_html(event, mistakes)
    assert "\u274c" in out  # fail icon
    assert "Mistakes" in out
    assert "[logic] d" in out


def test_event_cell_tooltip_omits_mistakes_section_when_none():
    event = {
        "event_type": "solve",
        "success": True,
        "time_minutes": None,
        "hints_used": 0,
    }
    out = event_cell_tooltip_html(event, [])
    assert "Mistakes" not in out


def test_pattern_tooltip_html_returns_empty_string_when_nothing_to_show():
    assert pattern_tooltip_html({}) == ""
    assert (
        pattern_tooltip_html(
            {"mistakes": [], "struggling_concepts": [], "concept_notes": []}
        )
        == ""
    )


def test_pattern_tooltip_html_escapes_concept_notes():
    """Regression test: real concept_understanding.notes values also contain literal
    '<'/'>' characters (e.g. complexity comparisons like 'O(n) < O(n^2)')."""
    pat = {
        "mistakes": [],
        "struggling_concepts": [],
        "concept_notes": [
            {
                "concept": "Complexity",
                "notes": "O(n) < O(n^2) for large inputs",
                "understood": True,
            }
        ],
        "concept_notes_total": 1,
    }
    out = pattern_tooltip_html(pat)
    assert "&lt;" in out
    assert "O(n) < O(n^2)" not in out


def test_pattern_tooltip_html_shows_struggling_concepts_and_truncation_hint():
    pat = {
        "mistakes": [],
        "struggling_concepts": [
            {"concept": "recursion base case", "source": "not_understood"},
            {
                "concept": "dp transitions",
                "source": "multiple_explanations",
                "explanation_count": 3,
            },
        ],
        "concept_notes": [{"concept": "c1", "notes": "n1", "understood": True}],
        "concept_notes_total": 4,
    }
    out = pattern_tooltip_html(pat)
    assert "recursion base case" in out
    assert "not yet understood" in out
    assert "explained 3x" in out
    assert "+3 more" in out


def test_tooltip_css_lets_the_box_itself_receive_hover():
    """Regression test: `pointer-events: none` on `.dsa-tt-box` used to make the box
    hover-through, so moving the mouse from the trigger glyph into a long tooltip to
    read/scroll it dropped the hover instantly. The box must accept hover directly."""
    css = _css_without_comments(TOOLTIP_CSS)
    assert "pointer-events: none" not in css
    assert ".dsa-tt-box:hover" in css


def test_tooltip_css_has_no_gap_between_trigger_and_box():
    """Regression test: a gap between the trigger and the box (previously `top:
    125%`) is a dead zone neither element hovers, dropping the hover mid-transit."""
    css = _css_without_comments(TOOLTIP_CSS)
    assert "top: 100%" in css
    assert "125%" not in css


def test_pattern_tooltip_html_includes_pattern_wide_mistakes():
    pat = {
        "mistakes": [
            {
                "mistake_type": "logic",
                "description": "pattern-wide issue",
                "lesson_learned": None,
                "recurrence_count": 2,
            }
        ],
        "struggling_concepts": [],
        "concept_notes": [],
    }
    out = pattern_tooltip_html(pat)
    assert "pattern-wide issue" in out
    assert "flagged 2x in this pattern" in out
