"""What the tools share: the active session, its track and the next problem."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from .. import paths
from ..curriculum import (
    DEFAULT_CURRICULUM_MODE,
    SELECTABLE_CURRICULUM_MODES,
    find_quest,
)
from ..services.dashboard_service import next_new_problem

if TYPE_CHECKING:
    from ..storage.db import Database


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
    return find_quest(found["problem_id"], mode or DEFAULT_CURRICULUM_MODE)


def _get_solutions_dir() -> Path:
    """Get the solutions directory path."""
    return paths.SOLUTIONS_DIR
