"""Quest and curriculum helper functions for DSA Coach tools.

Pure curriculum lookup and canonicalization functions live in
``dsa_coach.curriculum`` so storage/service layers don't depend on ``tools``;
they are re-exported under their historical ``_``-prefixed names here for
backward compatibility.
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from .. import paths
from ..curriculum import (
    CURRICULUM_MODES,
    DEFAULT_CURRICULUM_MODE,
    SELECTABLE_CURRICULUM_MODES,
    _iter_problems,
    _quest_result,
    _tokenize,
)
from ..curriculum import (
    count_total_quests_for_pattern as _count_total_quests_for_pattern,
)
from ..curriculum import (
    find_quest as _find_quest,
)
from ..curriculum import (
    find_similar_quests as _find_similar_quests,
)
from ..curriculum import (
    get_all_quests_for_pattern as _get_all_quests_for_pattern,
)
from ..curriculum import (
    get_curriculum as _get_curriculum,
)
from ..curriculum import (
    get_pattern_concepts as _get_pattern_concepts,
)
from ..curriculum import (
    get_pattern_from_curriculum as _get_pattern_from_curriculum,
)
from ..curriculum import (
    mode_search_order as _mode_search_order,
)
from ..curriculum import (
    normalize_pattern_id as _normalize_pattern_id,
)
from ..curriculum import (
    normalize_quest_id as _normalize_quest_id,
)
from ..curriculum import (
    resolve_canonical_quest_id as _resolve_canonical_quest_id,
)

if TYPE_CHECKING:
    from ..storage.db import Database

__all__ = [
    "CURRICULUM_MODES",
    "DEFAULT_CURRICULUM_MODE",
    "SELECTABLE_CURRICULUM_MODES",
    "_count_total_quests_for_pattern",
    "_find_quest",
    "_find_similar_quests",
    "_get_active_mode",
    "_get_all_quests_for_pattern",
    "_get_curriculum",
    "_get_pattern_concepts",
    "_get_pattern_from_curriculum",
    "_get_solutions_dir",
    "_is_pattern_unlocked",
    "_iter_problems",
    "_mode_search_order",
    "_normalize_pattern_id",
    "_normalize_quest_id",
    "_quest_result",
    "_recommend_next_quest",
    "_resolve_canonical_quest_id",
    "_resolve_session",
    "_set_active_mode",
    "_tokenize",
    "should_create_note",
]


async def _resolve_session(
    db: Database, user_id: str = "default", session_id: str | None = None
):
    """Fetch the explicitly targeted session if provided, else the latest session."""
    if session_id:
        session = await db.get_session(session_id)
        if session is not None:
            return session
    return await db.get_latest_session(user_id)


async def _get_active_mode(
    db: Database, user_id: str = "default", session_id: str | None = None
) -> str:
    """Read the user's active curriculum mode from session metadata.

    Defaults to ``fast_track`` when unset or invalid. Stored in the existing
    ``sessions.metadata`` JSON column (no schema migration required).
    """
    session = await _resolve_session(db, user_id, session_id)
    if session and isinstance(session.metadata, dict):
        mode = session.metadata.get("active_curriculum_mode")
        if mode in SELECTABLE_CURRICULUM_MODES:
            return mode
    return DEFAULT_CURRICULUM_MODE


async def _set_active_mode(
    db: Database,
    mode: str,
    user_id: str = "default",
    session_id: str | None = None,
) -> bool:
    """Persist the active curriculum mode in session metadata.

    Returns False for invalid modes. Creates a session if none exists yet.
    """
    if mode not in SELECTABLE_CURRICULUM_MODES:
        return False
    session = await _resolve_session(db, user_id, session_id)
    if session is None:
        session = await db.create_session(user_id=user_id, session_type="general")
    metadata = dict(session.metadata or {})
    metadata["active_curriculum_mode"] = mode
    session.metadata = metadata
    await db.update_session(session)
    return True


def _is_pattern_unlocked(
    pattern: dict,
    completed_patterns: set[str],
    mode: str = "fast_track",
) -> bool:
    """Check if all prerequisites are satisfied."""
    prerequisites = pattern.get("prerequisites", [])
    if not prerequisites:
        return True

    for prereq_id in prerequisites:
        if prereq_id in completed_patterns:
            continue

        prereq_total = _count_total_quests_for_pattern(prereq_id)
        if prereq_total == 0:
            # Theory-only prerequisite patterns are considered satisfied.
            continue
        return False

    return True


async def _recommend_next_quest(
    db: Database,
    user_id: str,
    mode: str = "fast_track",
) -> dict | None:
    """Recommend the next quest using DB-native state."""
    completed = await db.get_completed_quests(user_id)
    completed_ids = {c.quest_id for c in completed}

    # Priority 1: due review patterns first.
    due_reviews = await db.get_due_reviews(user_id)
    for review in due_reviews:
        for candidate in _get_all_quests_for_pattern(review.pattern_id, mode):
            candidate_id = candidate.get("id")
            if candidate_id and candidate_id not in completed_ids:
                quest = _find_quest(candidate_id, mode)
                if quest:
                    return quest

    # Priority 2: weakest unlocked pattern (favor continuing in-progress patterns).
    all_progress = await db.get_all_pattern_progress(user_id)
    progress_map = {p.pattern_id: p for p in all_progress}
    completed_patterns = {p.pattern_id for p in all_progress if p.mastered}

    ranked_patterns = []
    for pattern in _get_curriculum(mode):
        pattern_id = pattern.get("pattern_id")
        if not pattern_id:
            continue
        if not _is_pattern_unlocked(pattern, completed_patterns, mode):
            continue
        progress = progress_map.get(pattern_id)
        has_started = progress is not None and progress.quests_completed > 0
        progress_value = progress.progress if progress is not None else 0
        sequence_order = pattern.get("sequence_order", 999)
        ranked_patterns.append(
            (0 if has_started else 1, progress_value, sequence_order, pattern_id)
        )

    for _, _, _, pattern_id in sorted(ranked_patterns):
        for candidate in _get_all_quests_for_pattern(pattern_id, mode):
            candidate_id = candidate.get("id")
            if candidate_id and candidate_id not in completed_ids:
                quest = _find_quest(candidate_id, mode)
                if quest:
                    return quest

    return None


def _get_solutions_dir() -> Path:
    """Get the solutions directory path."""
    return paths.SOLUTIONS_DIR


def should_create_note(
    pattern: str,
    progress: float,
    session_messages: int,
    progress_gain: float,
) -> tuple[bool, str]:
    """Determine if a pattern note should be created after a learning session.

    Args:
        pattern: Pattern name
        progress: Current progress level
        session_messages: Number of messages in session
        progress_gain: Progress increase from session

    Returns:
        (should_create: bool, reason: str)
    """
    # Don't create note if session was too short
    if session_messages < 4:
        return (False, "Session too short (< 4 messages)")

    # Create note if progress is now above threshold (pattern understood)
    if progress >= 40 and progress_gain > 10:
        return (
            True,
            f"Pattern learned (progress: {progress:.0f}%, gain: +{progress_gain:.0f}%)",
        )

    # Create note if session was substantial even if progress is still low
    if session_messages >= 10:
        return (True, f"Substantial session ({session_messages} messages)")

    return (False, "Session didn't meet thresholds for note creation")
