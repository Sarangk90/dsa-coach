"""Curriculum management: quest and pattern lookup, canonicalization, and mode search."""

from __future__ import annotations

import json
import re
from typing import Any

from . import paths
from .id_mappings import get_new_pattern_id, get_new_problem_id, is_old_format_id

# All curriculum modes, in default search/preference order.
# "complete" is a stub kept last for backward compatibility.
CURRICULUM_MODES: list[str] = ["fast_track", "neetcode_150", "complete"]

# Modes a user can actively select/practice in (excludes the "complete" stub).
SELECTABLE_CURRICULUM_MODES: set[str] = {"fast_track", "neetcode_150"}
DEFAULT_CURRICULUM_MODE: str = "fast_track"

# Module-level cache for curriculum data
_curriculum_cache: dict[str, Any] | None = None


def get_curriculum_data() -> dict[str, Any]:
    """Load the full curriculum data from quests.json (V2 structure only).

    Data is cached after first load for performance.
    """
    global _curriculum_cache
    if _curriculum_cache is not None:
        return _curriculum_cache

    if paths.QUESTS_FILE.exists():
        with paths.QUESTS_FILE.open(encoding="utf-8") as f:
            data: dict[str, Any] = json.load(f)
    else:
        data = {}

    # Ensure V2 structure
    assert "curriculum" in data, "Expected V2 quest structure with 'curriculum' key"
    assert "quests" not in data, "V1 'quests' array no longer supported"
    assert "days" not in data, "V1 'days' structure no longer supported"

    _curriculum_cache = data
    return data


def mode_search_order(mode: str = DEFAULT_CURRICULUM_MODE) -> list[str]:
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


def get_curriculum(mode: str = DEFAULT_CURRICULUM_MODE) -> list[dict[str, Any]]:
    """Get curriculum patterns for a specific mode."""
    data = get_curriculum_data()
    return data.get("curriculum", {}).get(mode, [])


def get_pattern_by_id(pattern_id: str, mode: str) -> dict[str, Any] | None:
    """Get pattern details by pattern_id."""
    curriculum = get_curriculum(mode)
    for pattern in curriculum:
        if pattern.get("pattern_id") == pattern_id:
            return pattern
    return None


def get_pattern_from_curriculum(
    pattern_id: str, mode: str = DEFAULT_CURRICULUM_MODE
) -> dict[str, Any] | None:
    """Get pattern details from V2 curriculum structure (checks multiple modes)."""
    for curriculum_mode in mode_search_order(mode):
        result = get_pattern_by_id(pattern_id, curriculum_mode)
        if result is not None:
            return result
    return None


def get_pattern_name(pattern_id: str, mode: str = DEFAULT_CURRICULUM_MODE) -> str:
    """
    Get human-readable pattern name from pattern_id.

    Pattern IDs use human-readable slugs (e.g., sliding_window, arrays_hashing).

    Falls back to title-cased pattern_id if not found.
    """
    pattern = get_pattern_by_id(pattern_id, mode)
    if pattern:
        return pattern.get("pattern_name", pattern_id)

    # Fallback: format nicely (sliding_window -> Sliding Window)
    return pattern_id.replace("_", " ").title()


def get_problem_by_id(problem_id: str, mode: str) -> dict[str, Any] | None:
    """Get problem details by problem_id."""
    curriculum = get_curriculum(mode)

    for pattern in curriculum:
        for concept in pattern.get("concepts", []):
            for problem in concept.get("practice_problems", []):
                if problem.get("problem_id") == problem_id:
                    # Enrich with pattern and concept info
                    return {
                        **problem,
                        "pattern_id": pattern.get("pattern_id"),
                        "pattern_name": pattern.get("pattern_name"),
                        "concept_id": concept.get("concept_id"),
                        "concept_name": concept.get("concept_name"),
                    }

    return None


def get_problem_name(problem_id: str, mode: str = DEFAULT_CURRICULUM_MODE) -> str:
    """
    Get human-readable problem name from problem_id.

    Falls back to title-cased problem_id if not found.
    """
    problem = get_problem_by_id(problem_id, mode)
    if problem:
        return problem.get("problem_name", problem_id)

    # Fallback: format nicely (arrays_hashing_two_sum -> Arrays Hashing Two Sum)
    return problem_id.replace("_", " ").title()


def normalize_pattern_id(pattern_id: str) -> str:
    """Normalize pattern ID, converting old ft_* format to new slugs if needed."""
    if is_old_format_id(pattern_id):
        return get_new_pattern_id(pattern_id)
    return pattern_id


def normalize_quest_id(quest_id: str) -> str:
    """Normalize quest/problem ID, converting old ft_* format to new slugs if needed."""
    if is_old_format_id(quest_id):
        return get_new_problem_id(quest_id)
    return quest_id


def _tokenize(text: str) -> set[str]:
    """Split text into a set of lowercase alphanumeric tokens."""
    return {tok for tok in re.split(r"[^a-z0-9]+", text.lower()) if tok}


def _quest_result(problem: dict, pattern: dict, concept: dict) -> dict[str, Any]:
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
    for curriculum_mode in mode_search_order(mode):
        for pattern in data.get("curriculum", {}).get(curriculum_mode, []):
            for concept in pattern.get("concepts", []):
                for problem in concept.get("practice_problems", []):
                    yield problem, pattern, concept


def find_quest(
    quest_id: str, mode: str = DEFAULT_CURRICULUM_MODE
) -> dict[str, Any] | None:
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
    best_match: dict[str, Any] | None = None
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


def resolve_canonical_quest_id(
    quest_id: str, mode: str = DEFAULT_CURRICULUM_MODE
) -> str:
    """Resolve a quest lookup key to the curriculum's canonical problem_id."""
    normalized = normalize_quest_id(quest_id)
    quest = find_quest(normalized, mode)
    if quest and quest.get("id"):
        return str(quest["id"])
    return normalized


def find_similar_quests(quest_id: str, max_results: int = 5) -> list[str]:
    """Find quest IDs similar to the given ID (for suggestions)."""
    data = get_curriculum_data()
    words = set(quest_id.lower().replace("_", " ").replace("-", " ").split())

    matches = []
    for curriculum_mode in mode_search_order():
        curriculum = data.get("curriculum", {}).get(curriculum_mode, [])
        for pattern in curriculum:
            for concept in pattern.get("concepts", []):
                for problem in concept.get("practice_problems", []):
                    problem_id = problem.get("problem_id", "")
                    problem_words = set(problem_id.lower().replace("_", " ").split())
                    overlap = len(words & problem_words)
                    if overlap > 0:
                        matches.append((overlap, problem_id))

    matches.sort(key=lambda x: x[0], reverse=True)
    return [m[1] for m in matches[:max_results]]


def get_all_quests_for_pattern(
    pattern_id: str, mode: str = DEFAULT_CURRICULUM_MODE
) -> list[dict[str, Any]]:
    """Get all quests for a specific pattern."""
    pattern = get_pattern_from_curriculum(pattern_id, mode)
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


def load_all_problems(source: str | None = None) -> list[dict[str, Any]]:
    """Load deduped curriculum problems with metadata across fast_track + neetcode_150.

    Args:
        source: Optional viewing lens (``"fast_track"`` or ``"neetcode_150"``).
            ``None`` returns the full deduped union (fast_track winning ties).
    """
    quests = get_curriculum_data()
    problems: list[dict[str, Any]] = []
    seen: set[str] = set()

    for mode in ("fast_track", "neetcode_150"):
        for pattern in quests.get("curriculum", {}).get(mode, []):
            pattern_id = pattern.get("pattern_id", "")
            pattern_name = pattern.get("pattern_name", "")
            for concept in pattern.get("concepts", []):
                concept_name = concept.get("concept_name", "")
                for problem in concept.get("practice_problems", []):
                    problem_id = problem.get("problem_id", "")
                    if not problem_id or problem_id in seen:
                        continue
                    seen.add(problem_id)

                    tags = problem.get("tags", [])
                    slice_num = 0
                    for i in (1, 2, 3):
                        if f"slice-{i}" in tags:
                            slice_num = i
                            break

                    problems.append(
                        {
                            "problem_id": problem_id,
                            "problem_name": problem.get("problem_name", ""),
                            "pattern_id": pattern_id,
                            "pattern_name": pattern_name,
                            "concept_name": concept_name,
                            "difficulty": problem.get("difficulty", "medium"),
                            "leetcode_url": (
                                problem.get("leetcode_url") or problem.get("url") or ""
                            ),
                            "reason_for_selection": problem.get(
                                "reason_for_selection", ""
                            ),
                            "tags": tags,
                            "slice": slice_num,
                            "is_google_l6": "google-l6" in tags,
                            "source": mode,
                        }
                    )

    if source:
        problems = [p for p in problems if p["source"] == source]

    return problems


def count_total_quests_for_pattern(
    pattern_id: str, mode: str = DEFAULT_CURRICULUM_MODE
) -> int:
    """Count total practice problems for a pattern in the preferred mode.

    Searches the preferred ``mode`` first, then other modes, returning the
    count from the first mode that defines the pattern. This keeps fast_track
    denominators unchanged while letting neetcode-only patterns resolve.
    """
    for curriculum_mode in mode_search_order(mode):
        pattern = get_pattern_by_id(pattern_id, curriculum_mode)
        if pattern:
            return sum(
                len(concept.get("practice_problems", []))
                for concept in pattern.get("concepts", [])
            )
    return 0


def get_pattern_concepts(
    pattern_id: str, mode: str = DEFAULT_CURRICULUM_MODE
) -> list[str]:
    """Get all concept names for a pattern."""
    for curriculum_mode in mode_search_order(mode):
        pattern = get_pattern_by_id(pattern_id, curriculum_mode)
        if pattern:
            return [
                c.get("concept_name", c.get("concept_id", ""))
                for c in pattern.get("concepts", [])
            ]
    return []
