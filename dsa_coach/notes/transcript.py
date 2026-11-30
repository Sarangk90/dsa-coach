"""Transcript formatting and session grouping utilities for note generation."""

from __future__ import annotations

from dsa_coach.storage.models import Message

# Words that signal confusion, mistakes, or breakthroughs — prioritized in mid-session sampling
_SIGNAL_WORDS = frozenset(
    {
        "mistake",
        "wrong",
        "error",
        "confused",
        "aha",
        "realize",
        "oops",
        "incorrect",
        "stuck",
        "misunderstand",
        "not sure",
        "actually",
        "wait",
        "i think i see",
    }
)


def count_dialogue_turns(messages: list[Message]) -> int:
    """Count user + assistant messages only."""
    return sum(1 for m in messages if m.role in ("user", "assistant"))


def format_session_transcript(messages: list[Message], *, max_turns: int = 40) -> str:
    """Format messages for LLM prompt with head + signal + tail sampling.

    Sampling strategy: take first third, last third, then fill remaining
    slots with signal-word turns from the middle (mistakes, confusions, breakthroughs).
    This keeps prompt size bounded while preserving problem setup, resolution,
    and the moments where learning actually happened.
    """
    dialogue = [m for m in messages if m.role in ("user", "assistant") and m.content]

    if len(dialogue) <= max_turns:
        selected = dialogue
    else:
        third = max(1, max_turns // 3)
        head = dialogue[:third]
        tail = dialogue[-third:]
        mid = dialogue[third:-third]
        head_tail_ids = {m.id for m in head + tail}

        signals = [
            m
            for m in mid
            if any(w in m.content.lower() for w in _SIGNAL_WORDS)
            and m.id not in head_tail_ids
        ][:third]

        selected = head + signals + tail

    lines = [
        f"[{'User' if m.role == 'user' else 'Coach'}]: {m.content.strip()}"
        for m in selected
    ]
    return "\n\n".join(lines)


def group_sessions_by_pattern(sessions: list[dict]) -> dict[str, list[dict]]:
    """Group session dicts by current_pattern; sessions with no pattern are dropped."""
    groups: dict[str, list[dict]] = {}
    for s in sessions:
        pid = s.get("current_pattern")
        if pid:
            groups.setdefault(pid, []).append(s)
    return groups


def rank_patterns_by_recency(sessions: list[dict]) -> list[str]:
    """Return unique pattern IDs ordered by most-recently-active session."""
    seen: set[str] = set()
    result: list[str] = []
    for s in sorted(sessions, key=lambda x: x.get("updated_at", ""), reverse=True):
        pid = s.get("current_pattern")
        if pid and pid not in seen:
            seen.add(pid)
            result.append(pid)
    return result
