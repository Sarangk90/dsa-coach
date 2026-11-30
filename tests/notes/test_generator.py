"""Tests for dsa_coach/notes/generator.py"""

from unittest.mock import patch

from dsa_coach.notes.generator import (
    assemble_pattern_note,
    build_frontmatter,
    extract_session_digest,
    pattern_note_filename,
    synthesize_reference_section,
    synthesize_revision_section,
)

MOCK_DIGEST = '{"date": "2026-01-01", "quest": "word_ladder", "what_worked": ["BFS queue"], "what_didnt_work": [], "mistakes": [], "breakthroughs": ["queue vs stack clarity"], "still_shaky": [], "problems_discussed": ["word_ladder"], "coach_techniques_that_helped": []}'

MOCK_REVISION = "# Graphs — Revision\n\n## At a Glance\n- Use BFS for shortest path\n\n## Before You Code Checklist\n- visited set"
MOCK_REFERENCE = (
    "# Graphs — Pattern Reference\n\n## Core Concept\nGraph traversal via BFS/DFS"
)


class TestExtractSessionDigest:
    @patch("dsa_coach.notes.generator.get_ai_response_with_usage")
    def test_returns_text_and_token_counts(self, mock_ai):
        mock_ai.return_value = (MOCK_DIGEST, 120, 60)
        text, inp, out = extract_session_digest(
            transcript="[User]: how do I do BFS?\n\n[Coach]: start from source",
            session_meta={"date": "2026-01-01", "quest": "word_ladder"},
            pattern_name="Graphs",
        )
        assert "what_worked" in text
        assert inp == 120
        assert out == 60

    @patch("dsa_coach.notes.generator.get_ai_response_with_usage")
    def test_passes_pattern_name_to_prompt(self, mock_ai):
        mock_ai.return_value = (MOCK_DIGEST, 100, 50)
        extract_session_digest(
            "transcript", {"date": "2026-01-01", "quest": "q1"}, "Sliding Window"
        )
        call_args = mock_ai.call_args
        # pattern name should appear somewhere in the prompt
        assert "Sliding Window" in call_args[0][0]


class TestSynthesizeRevisionSection:
    @patch("dsa_coach.notes.generator.get_ai_response_with_usage")
    def test_returns_revision_content(self, mock_ai):
        mock_ai.return_value = (MOCK_REVISION, 300, 200)
        result, inp, out = synthesize_revision_section(
            digests=[MOCK_DIGEST],
            learning_context={
                "solid_concepts": ["BFS"],
                "shaky_concepts": [],
                "mistakes": [],
                "teaching_history": [],
            },
            pattern_name="Graphs",
        )
        assert "Revision" in result
        assert inp == 300
        assert out == 200


class TestSynthesizeReferenceSection:
    @patch("dsa_coach.notes.generator.get_ai_response_with_usage")
    def test_returns_reference_content(self, mock_ai):
        mock_ai.return_value = (MOCK_REFERENCE, 250, 180)
        result, inp, out = synthesize_reference_section(
            digests=[MOCK_DIGEST],
            pattern_meta={"pattern_name": "Graphs", "description": "Graph traversal"},
            pattern_name="Graphs",
        )
        assert "Reference" in result

    @patch("dsa_coach.notes.generator.get_ai_response_with_usage")
    def test_does_not_send_full_digests_to_pass3(self, mock_ai):
        """Pass 3 prompt should NOT contain raw personal narrative from digests."""
        mock_ai.return_value = (MOCK_REFERENCE, 100, 80)
        synthesize_reference_section(
            digests=[MOCK_DIGEST],
            pattern_meta={"pattern_name": "Graphs", "description": "Graph traversal"},
            pattern_name="Graphs",
        )
        prompt = mock_ai.call_args[0][0]
        # Full digest JSON should not appear verbatim — only extracted facts
        assert '"what_didnt_work"' not in prompt
        assert '"coach_techniques_that_helped"' not in prompt


class TestAssemblePatternNote:
    def test_revision_before_reference(self):
        note = assemble_pattern_note(
            "---\ntitle: Graphs\n---", MOCK_REVISION, MOCK_REFERENCE
        )
        assert note.index("Revision") < note.index("Pattern Reference")

    def test_contains_separator(self):
        note = assemble_pattern_note(
            "---\ntitle: Graphs\n---", MOCK_REVISION, MOCK_REFERENCE
        )
        assert "\n---\n" in note

    def test_frontmatter_at_top(self):
        note = assemble_pattern_note(
            "---\ntitle: Graphs\n---", MOCK_REVISION, MOCK_REFERENCE
        )
        assert note.startswith("---")


class TestBuildFrontmatter:
    def test_required_fields_present(self):
        fm = build_frontmatter(
            "graphs", "Graphs", source_session_count=5, date="2026-06-12"
        )
        assert "title: Graphs" in fm
        assert "pattern_id: graphs" in fm
        assert "source_sessions: 5" in fm
        assert "date: 2026-06-12" in fm

    def test_tags_include_revision_and_pattern(self):
        fm = build_frontmatter(
            "graphs", "Graphs", source_session_count=3, date="2026-06-12"
        )
        assert "dsa/pattern" in fm
        assert "dsa/revision" in fm
        assert "dsa/pattern/graphs" in fm

    def test_generated_by_marker(self):
        fm = build_frontmatter(
            "graphs", "Graphs", source_session_count=1, date="2026-06-12"
        )
        assert "generated_by: dsa-coach" in fm


class TestPatternNoteFilename:
    def test_single_word(self):
        assert pattern_note_filename("graphs") == "Graphs.md"

    def test_multi_word(self):
        assert pattern_note_filename("sliding_window") == "Sliding Window.md"

    def test_complex(self):
        assert pattern_note_filename("two_pointers") == "Two Pointers.md"
