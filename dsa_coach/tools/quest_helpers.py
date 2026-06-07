"""Quest and curriculum helper functions for DSA Coach tools."""

from __future__ import annotations

import re
from pathlib import Path
from typing import TYPE_CHECKING

from .. import paths
from ..curriculum import get_curriculum, get_curriculum_data, get_pattern_by_id
from ..id_mappings import get_new_pattern_id, get_new_problem_id, is_old_format_id

if TYPE_CHECKING:
    from ..storage.db import Database

# All curriculum modes, in default search/preference order.
# "complete" is a stub kept last for backward compatibility.
CURRICULUM_MODES: list[str] = ["fast_track", "neetcode_150", "complete"]

# Modes a user can actively select/practice in (excludes the "complete" stub).
SELECTABLE_CURRICULUM_MODES: set[str] = {"fast_track", "neetcode_150"}
DEFAULT_CURRICULUM_MODE: str = "fast_track"


def _mode_search_order(mode: str = DEFAULT_CURRICULUM_MODE) -> list[str]:
    """Return curriculum modes to search, preferred ``mode`` first, deduped.

    Lookups resolve a problem/pattern by id across every mode so that a problem
    surfaced in any mode (e.g. neetcode_150) is always findable. The preferred
    mode is searched first so mode-specific metadata wins on ties.
    """
    seen: set[str] = set()
    order: list[str] = []
    for m in [mode, *CURRICULUM_MODES]:
        if m and m not in seen:
            seen.add(m)
            order.append(m)
    return order


async def _get_active_mode(db: Database, user_id: str = "default") -> str:
    """Read the user's active curriculum mode from session metadata.

    Defaults to ``fast_track`` when unset or invalid. Stored in the existing
    ``sessions.metadata`` JSON column (no schema migration required).
    """
    session = await db.get_latest_session(user_id)
    if session and isinstance(session.metadata, dict):
        mode = session.metadata.get("active_curriculum_mode")
        if mode in SELECTABLE_CURRICULUM_MODES:
            return mode
    return DEFAULT_CURRICULUM_MODE


async def _set_active_mode(db: Database, mode: str, user_id: str = "default") -> bool:
    """Persist the active curriculum mode in session metadata.

    Returns False for invalid modes. Creates a session if none exists yet.
    """
    if mode not in SELECTABLE_CURRICULUM_MODES:
        return False
    session = await db.get_latest_session(user_id)
    if session is None:
        session = await db.create_session(user_id=user_id, session_type="general")
    metadata = dict(session.metadata or {})
    metadata["active_curriculum_mode"] = mode
    session.metadata = metadata
    await db.update_session(session)
    return True


def _normalize_pattern_id(pattern_id: str) -> str:
    """Normalize pattern ID, converting old ft_* format to new slugs if needed."""
    if is_old_format_id(pattern_id):
        return get_new_pattern_id(pattern_id)
    return pattern_id


def _normalize_quest_id(quest_id: str) -> str:
    """Normalize quest/problem ID, converting old ft_* format to new slugs if needed."""
    if is_old_format_id(quest_id):
        return get_new_problem_id(quest_id)
    return quest_id


def _resolve_canonical_quest_id(
    quest_id: str, mode: str = DEFAULT_CURRICULUM_MODE
) -> str:
    """Resolve a quest lookup key to the curriculum's canonical problem_id."""
    normalized = _normalize_quest_id(quest_id)
    quest = _find_quest(normalized, mode)
    if quest and quest.get("id"):
        return quest["id"]
    return normalized


def _tokenize(text: str) -> set[str]:
    """Split text into a set of lowercase alphanumeric tokens."""
    return {tok for tok in re.split(r"[^a-z0-9]+", text.lower()) if tok}


def _quest_result(problem: dict, pattern: dict, concept: dict) -> dict:
    """Build the normalized quest dict returned by lookups."""
    return {
        **problem,
        "id": problem.get("problem_id"),
        "title": problem.get("problem_name"),
        "pattern_id": pattern.get("pattern_id"),
        "pattern_name": pattern.get("pattern_name"),
        "pattern": pattern.get("pattern_id"),
        "concept_id": concept.get("concept_id"),
        "concept_name": concept.get("concept_name"),
        "link": problem.get("url"),
    }


def _iter_problems(data: dict, mode: str):
    """Yield (problem, pattern, concept) across modes, preferred mode first."""
    for curriculum_mode in _mode_search_order(mode):
        for pattern in data.get("curriculum", {}).get(curriculum_mode, []):
            for concept in pattern.get("concepts", []):
                for problem in concept.get("practice_problems", []):
                    yield problem, pattern, concept


def _find_quest(quest_id: str, mode: str = "fast_track") -> dict | None:
    """Find a quest/problem by exact ID, exact name, or safe token match.

    Matching is layered to avoid resolving a specific alias to a less-specific
    problem (e.g. ``two_sum_ii`` must never match *Two Sum*):

    1. exact ``problem_id``
    2. exact (token-equal) ``problem_name``
    3. token-superset: the query's tokens must all appear in the candidate's
       id/name tokens; the most specific candidate (fewest extra name tokens,
       then shortest name) wins. Returns ``None`` when no candidate covers all
       query tokens, rather than guessing a wrong problem.
    """
    data = get_curriculum_data()

    # Pass 1: exact problem_id match.
    for problem, pattern, concept in _iter_problems(data, mode):
        if problem.get("problem_id") == quest_id:
            return _quest_result(problem, pattern, concept)

    query_tokens = _tokenize(quest_id)
    if not query_tokens:
        return None

    # Pass 2: exact normalized problem_name match.
    for problem, pattern, concept in _iter_problems(data, mode):
        if _tokenize(problem.get("problem_name", "")) == query_tokens:
            return _quest_result(problem, pattern, concept)

    # Pass 3: token-superset, most-specific candidate wins.
    best_match: dict | None = None
    best_key: tuple[int, int] | None = None
    for problem, pattern, concept in _iter_problems(data, mode):
        name = problem.get("problem_name", "")
        name_tokens = _tokenize(name)
        candidate_tokens = _tokenize(problem.get("problem_id", "")) | name_tokens
        if not query_tokens <= candidate_tokens:
            continue
        key = (len(name_tokens - query_tokens), len(name))
        if best_key is None or key < best_key:
            best_key = key
            best_match = _quest_result(problem, pattern, concept)

    return best_match


def _find_similar_quests(quest_id: str, max_results: int = 5) -> list[str]:
    """Find quest IDs similar to the given ID (for suggestions)."""
    data = get_curriculum_data()
    quest_id_lower = quest_id.lower()

    # Extract key words from the quest_id
    words = set(quest_id_lower.replace("_", " ").replace("-", " ").split())

    # Find quests with overlapping words
    matches = []
    for curriculum_mode in _mode_search_order():
        curriculum = data.get("curriculum", {}).get(curriculum_mode, [])
        for pattern in curriculum:
            for concept in pattern.get("concepts", []):
                for problem in concept.get("practice_problems", []):
                    problem_id = problem.get("problem_id", "")
                    problem_words = set(problem_id.lower().replace("_", " ").split())

                    # Count overlapping words
                    overlap = len(words & problem_words)
                    if overlap > 0:
                        matches.append((overlap, problem_id))

    # Sort by overlap count (descending) and return top matches
    matches.sort(key=lambda x: x[0], reverse=True)
    return [m[1] for m in matches[:max_results]]


def _get_pattern_from_curriculum(
    pattern_id: str, mode: str = "fast_track"
) -> dict | None:
    """Get pattern details from V2 curriculum structure (checks multiple modes)."""
    for curriculum_mode in _mode_search_order(mode):
        result = get_pattern_by_id(pattern_id, curriculum_mode)
        if result is not None:
            return result
    return None


def _get_curriculum(mode: str = "fast_track") -> list[dict]:
    """Get curriculum patterns for a specific mode."""
    return get_curriculum(mode)


def _get_all_quests_for_pattern(
    pattern_id: str, mode: str = "fast_track"
) -> list[dict]:
    """Get all quests for a specific pattern."""
    pattern = _get_pattern_from_curriculum(pattern_id, mode)
    if not pattern:
        return []

    result = []
    for concept in pattern.get("concepts", []):
        for problem in concept.get("practice_problems", []):
            result.append(
                {
                    "id": problem.get("problem_id"),
                    "title": problem.get("problem_name"),
                    "difficulty": problem.get("difficulty", "medium"),
                    "link": problem.get("url", ""),
                    "pattern": pattern_id,
                    "concept_id": concept.get("concept_id"),
                    "concept_name": concept.get("concept_name"),
                }
            )
    return result


def _count_total_quests_for_pattern(
    pattern_id: str, mode: str = DEFAULT_CURRICULUM_MODE
) -> int:
    """Count total practice problems for a pattern in the preferred mode.

    Searches the preferred ``mode`` first, then other modes, returning the
    count from the first mode that defines the pattern. This keeps fast_track
    denominators unchanged while letting neetcode-only patterns resolve.
    """
    for curriculum_mode in _mode_search_order(mode):
        pattern = get_pattern_by_id(pattern_id, curriculum_mode)
        if pattern:
            return sum(
                len(concept.get("practice_problems", []))
                for concept in pattern.get("concepts", [])
            )
    return 0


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


def _get_pattern_concepts(pattern_id: str, mode: str = "fast_track") -> list[str]:
    """Get all concept names for a pattern."""
    for curriculum_mode in _mode_search_order(mode):
        pattern = get_pattern_by_id(pattern_id, curriculum_mode)
        if pattern:
            return [
                c.get("concept_name", c.get("concept_id", ""))
                for c in pattern.get("concepts", [])
            ]
    return []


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
