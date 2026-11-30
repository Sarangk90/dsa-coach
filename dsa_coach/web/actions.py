"""Dashboard actions that mutate progress data (solves, reviews).

This is the only seam the Streamlit UI (`dashboard.py`) uses to record
progress. Each function opens a `SyncDatabase`, delegates to the shared
`progress_recorder` service (via `SyncDatabase.record_solve` /
`record_review_result`), and returns the outcome for the caller to render.

Testable without Streamlit: pass `db_path` to point at a temp database
instead of the real `coach.db`.

See docs/superpowers/specs/2026-08-08-dashboard-progress-marking-design.md.
"""

from __future__ import annotations

from pathlib import Path

from ..services.progress_recorder import ReviewOutcome, SolveOutcome
from ..storage.db import DEFAULT_DB_PATH
from ..storage.sync import SyncDatabase


def mark_solved(
    quest_id: str,
    *,
    time_minutes: int | None = None,
    hints_used: int = 0,
    user_id: str = "default",
    db_path: Path | str | None = None,
) -> SolveOutcome | None:
    """Mark ``quest_id`` as solved from the dashboard.

    Returns ``None`` when ``quest_id`` doesn't resolve to a curriculum
    problem. Re-marking an already-solved quest is a no-op (see
    ``SolveOutcome.already_completed``).
    """
    with SyncDatabase(db_path or DEFAULT_DB_PATH) as db:
        return db.record_solve(
            user_id,
            quest_id,
            time_minutes=time_minutes,
            hints_used=hints_used,
        )


def mark_reviewed(
    quest_id: str,
    *,
    success: bool = True,
    hints_used: int = 0,
    user_id: str = "default",
    db_path: Path | str | None = None,
) -> ReviewOutcome | None:
    """Record a spaced-repetition review Pass/Fail result from the dashboard.

    Returns ``None`` when ``quest_id`` has no completion record to review
    (it hasn't been solved yet).
    """
    with SyncDatabase(db_path or DEFAULT_DB_PATH) as db:
        return db.record_review_result(
            user_id,
            quest_id,
            success=success,
            hints_used=hints_used,
        )
