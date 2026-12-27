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
from ..services.dashboard_service import next_new_problem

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
    "_get_pattern_concepts",
    "_get_pattern_from_curriculum",
    "_get_solutions_dir",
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


async def _recommend_next_quest(
    db: Database,
    user_id: str,
    mode: str | None = "fast_track",
) -> dict | None:
    """Recommend the same new problem as the home page. No mode means all tracks."""
    found = next_new_problem(await db.get_completed_quests(user_id), mode)
    if not found:
        return None
    return _find_quest(found["problem_id"], mode or DEFAULT_CURRICULUM_MODE)


def _get_solutions_dir() -> Path:
    """Get the solutions directory path."""
    return paths.SOLUTIONS_DIR
