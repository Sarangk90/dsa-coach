"""Tests for dsa_coach/notes/transcript.py"""

from datetime import datetime

from dsa_coach.notes.transcript import (
    count_dialogue_turns,
    format_session_transcript,
    group_sessions_by_pattern,
    rank_patterns_by_recency,
)
from dsa_coach.storage.models import Message


def _msg(role: str, content: str, n: int = 0) -> Message:
    return Message(
        id=f"m{n}",
        session_id="s1",
        role=role,
        content=content,
        created_at=datetime(2026, 1, 1, n // 60, n % 60),
    )


class TestCountDialogueTurns:
    def test_counts_user_and_assistant_only(self):
        msgs = [
            _msg("user", "hi"),
            _msg("assistant", "hello"),
            _msg("tool_result", "data"),
        ]
        assert count_dialogue_turns(msgs) == 2

    def test_empty(self):
        assert count_dialogue_turns([]) == 0


class TestFormatSessionTranscript:
    def test_short_transcript_includes_all(self):
        msgs = [
            _msg("user", "solve this"),
            _msg("assistant", "let's think step by step"),
        ]
        result = format_session_transcript(msgs)
        assert "[User]: solve this" in result
        assert "[Coach]: let's think step by step" in result

    def test_skips_tool_messages(self):
        msgs = [
            _msg("tool_call", "tool data"),
            _msg("user", "hi"),
            _msg("assistant", "hey"),
        ]
        result = format_session_transcript(msgs)
        assert "tool data" not in result

    def test_caps_at_max_turns(self):
        msgs = [
            _msg("user" if i % 2 == 0 else "assistant", f"msg{i}", i) for i in range(80)
        ]
        result = format_session_transcript(msgs, max_turns=20)
        turn_count = result.count("[User]:") + result.count("[Coach]:")
        assert turn_count <= 20

    def test_signal_turns_preferred_in_mid(self):
        # Build 60 messages; inject a mistake-signal in the middle
        msgs = [
            _msg("user" if i % 2 == 0 else "assistant", f"msg{i}", i) for i in range(60)
        ]
        signal_idx = 30
        msgs[signal_idx] = _msg("user", "I made a mistake here", signal_idx)
        result = format_session_transcript(msgs, max_turns=20)
        assert "mistake" in result

    def test_empty_messages(self):
        assert format_session_transcript([]) == ""


class TestGroupSessionsByPattern:
    def test_groups_correctly(self):
        sessions = [
            {"id": "s1", "current_pattern": "graphs", "updated_at": "2026-01-01"},
            {"id": "s2", "current_pattern": "graphs", "updated_at": "2026-01-02"},
            {
                "id": "s3",
                "current_pattern": "sliding_window",
                "updated_at": "2026-01-03",
            },
            {"id": "s4", "current_pattern": None, "updated_at": "2026-01-04"},
        ]
        groups = group_sessions_by_pattern(sessions)
        assert set(groups.keys()) == {"graphs", "sliding_window"}
        assert len(groups["graphs"]) == 2
        assert len(groups["sliding_window"]) == 1

    def test_excludes_sessions_without_pattern(self):
        sessions = [{"id": "s1", "current_pattern": None}]
        assert group_sessions_by_pattern(sessions) == {}

    def test_empty_input(self):
        assert group_sessions_by_pattern([]) == {}


class TestRankPatternsByRecency:
    def test_most_recent_pattern_first(self):
        sessions = [
            {"current_pattern": "graphs", "updated_at": "2026-06-01T10:00:00"},
            {"current_pattern": "sliding_window", "updated_at": "2026-06-10T10:00:00"},
            {"current_pattern": "graphs", "updated_at": "2026-06-05T10:00:00"},
        ]
        result = rank_patterns_by_recency(sessions)
        assert result == ["sliding_window", "graphs"]

    def test_dedupes_patterns(self):
        sessions = [
            {"current_pattern": "graphs", "updated_at": "2026-06-01"},
            {"current_pattern": "graphs", "updated_at": "2026-06-02"},
        ]
        assert rank_patterns_by_recency(sessions) == ["graphs"]

    def test_skips_none_pattern(self):
        sessions = [
            {"current_pattern": None, "updated_at": "2026-06-10"},
            {"current_pattern": "graphs", "updated_at": "2026-06-01"},
        ]
        assert rank_patterns_by_recency(sessions) == ["graphs"]
