"""Synchronous wrapper for async Database operations.

This module provides a SyncDatabase class that wraps the async Database
for use in synchronous CLI commands.

Usage:
    with SyncDatabase() as db:
        profile = db.get_or_create_profile()
        due_reviews = db.get_due_reviews()
"""

import asyncio
import threading
from pathlib import Path

from ..services.progress_recorder import (
    ReviewOutcome,
    SolveOutcome,
    record_review_result,
    record_solve,
)
from .db import DEFAULT_DB_PATH, Database
from .models import (
    ConceptUnderstanding,
    Message,
    PatternProgress,
    PracticeEvent,
    QuestCompletion,
    Session,
    UserProfile,
)


def _has_running_loop() -> bool:
    """Return True if the calling thread currently has a running asyncio loop."""
    try:
        asyncio.get_running_loop()
        return True
    except RuntimeError:
        return False


class SyncDatabase:
    """Synchronous wrapper around async Database.

    Reuses a single event loop for the lifetime of the context manager so the
    underlying ``aiosqlite`` connection stays bound to one loop instead of
    creating and tearing down a fresh loop on every query. If entered from a
    thread that already has a running event loop (e.g. FastAPI/Tornado), runs
    the loop on a dedicated daemon worker thread so calls remain safe.
    """

    def __init__(self, db_path: Path | str = DEFAULT_DB_PATH):
        self._db = Database(db_path)
        self._connected = False
        self._loop: asyncio.AbstractEventLoop | None = None
        self._thread: threading.Thread | None = None

    def _start_loop(self) -> None:
        self._loop = asyncio.new_event_loop()
        if _has_running_loop():
            loop = self._loop
            self._thread = threading.Thread(
                target=loop.run_forever,
                name="dsa-coach-sync-db",
                daemon=True,
            )
            self._thread.start()

    def _stop_loop(self) -> None:
        if self._loop is None:
            return
        if self._thread is not None:
            self._loop.call_soon_threadsafe(self._loop.stop)
            self._thread.join(timeout=5)
            self._thread = None
        self._loop.close()
        self._loop = None

    def __enter__(self) -> "SyncDatabase":
        """Connect to database on context entry."""
        self._start_loop()
        try:
            self._run(self._db.connect())
            self._connected = True
        except Exception:
            self._stop_loop()
            raise
        return self

    def __exit__(self, _exc_type, _exc_val, _exc_tb) -> None:
        """Close database and dedicated event loop on context exit."""
        try:
            if self._connected:
                self._run(self._db.close())
                self._connected = False
        finally:
            self._stop_loop()

    def _run(self, coro):
        """Run an async coroutine synchronously on this instance's event loop."""
        if self._loop is None:
            return asyncio.run(coro)
        if self._thread is not None:
            return asyncio.run_coroutine_threadsafe(coro, self._loop).result()
        return self._loop.run_until_complete(coro)

    # ==================== Profile Operations ====================

    def get_or_create_profile(self, user_id: str = "default") -> UserProfile:
        """Get user profile, creating if it doesn't exist."""
        return self._run(self._db.get_or_create_profile(user_id))

    def update_profile(self, profile: UserProfile) -> None:
        """Update user profile."""
        self._run(self._db.update_profile(profile))

    def get_interview_date(self, user_id: str = "default") -> str | None:
        """Return the stored interview date (ISO string) or None."""
        return self._run(self._db.get_interview_date(user_id))

    def set_interview_date(self, user_id: str, interview_date: str | None) -> None:
        """Set/clear the interview date."""
        self._run(self._db.set_interview_date(user_id, interview_date))

    # ==================== Session Operations ====================

    def list_sessions(
        self, user_id: str = "default", limit: int | None = None
    ) -> list[dict]:
        """List sessions with preview info. limit=None returns all sessions."""
        actual_limit = limit if limit is not None else 10_000
        return self._run(self._db.list_sessions(user_id=user_id, limit=actual_limit))

    def get_messages(self, session_id: str) -> list[Message]:
        """Get all messages for a session, ordered by creation time."""
        return self._run(self._db.get_messages(session_id))

    def get_latest_session(self, user_id: str = "default") -> Session | None:
        """Get the most recent session for a user."""
        return self._run(self._db.get_latest_session(user_id))

    def create_session(
        self,
        user_id: str = "default",
        session_type: str = "general",
        current_pattern: str | None = None,
        current_quest: str | None = None,
    ) -> Session:
        """Create a new coaching session."""
        return self._run(
            self._db.create_session(
                user_id, session_type, current_pattern, current_quest
            )
        )

    def update_session(self, session: Session) -> None:
        """Update a session."""
        self._run(self._db.update_session(session))

    # ==================== Pattern Progress Operations ====================

    def get_pattern_progress(
        self, user_id: str, pattern_id: str
    ) -> PatternProgress | None:
        """Get progress for a specific pattern."""
        return self._run(self._db.get_pattern_progress(user_id, pattern_id))

    def get_all_pattern_progress(
        self, user_id: str = "default"
    ) -> list[PatternProgress]:
        """Get progress for all patterns for a user."""
        return self._run(self._db.get_all_pattern_progress(user_id))

    def upsert_pattern_progress(self, progress: PatternProgress) -> None:
        """Create or update pattern progress."""
        self._run(self._db.upsert_pattern_progress(progress))

    # ==================== Derived Stats (Single Source of Truth) ====================

    def get_derived_pattern_stats(
        self, user_id: str, pattern_id: str, quests_total: int | None = None
    ) -> dict[str, int | bool]:
        """Compute pattern stats from quest_completions table (source of truth)."""
        return self._run(
            self._db.get_derived_pattern_stats(user_id, pattern_id, quests_total)
        )

    def get_total_quests_completed(self, user_id: str = "default") -> int:
        """Count total completed quests from records (source of truth)."""
        return self._run(self._db.get_total_quests_completed(user_id))

    def get_derived_daily_stats(
        self, user_id: str, date_str: str
    ) -> dict[str, int | list[str]]:
        """Compute daily stats from quest_completions (source of truth)."""
        return self._run(self._db.get_derived_daily_stats(user_id, date_str))

    # ==================== Quest Completion Operations ====================

    def get_quest_completion(
        self, user_id: str, quest_id: str
    ) -> QuestCompletion | None:
        """Get completion record for a quest."""
        return self._run(self._db.get_quest_completion(user_id, quest_id))

    def get_completed_quests(
        self, user_id: str = "default", pattern_id: str | None = None
    ) -> list[QuestCompletion]:
        """Get all completed quests, optionally filtered by pattern."""
        return self._run(self._db.get_completed_quests(user_id, pattern_id))

    def get_due_reviews(self, user_id: str = "default") -> list[QuestCompletion]:
        """Get quests due for spaced repetition review."""
        return self._run(self._db.get_due_reviews(user_id))

    def upsert_quest_completion(self, completion: QuestCompletion) -> None:
        """Create or update quest completion."""
        self._run(self._db.upsert_quest_completion(completion))

    def record_solve(
        self,
        user_id: str,
        quest_id: str,
        *,
        success: bool = True,
        time_minutes: int | None = None,
        hints_used: int = 0,
    ) -> SolveOutcome | None:
        """Record a first-time solve (dashboard entry point).

        Delegates to the same `record_solve` service the `complete_quest`
        agent tool uses, so a solve marked from the dashboard behaves
        identically (scheduling, derived stats, milestones). Returns `None`
        when `quest_id` doesn't resolve to a curriculum problem.
        """
        return self._run(
            record_solve(
                self._db,
                user_id,
                quest_id,
                success=success,
                time_minutes=time_minutes,
                hints_used=hints_used,
            )
        )

    def record_review_result(
        self,
        user_id: str,
        quest_id: str,
        *,
        success: bool = True,
        hints_used: int = 0,
        next_review_in_days: int | None = None,
    ) -> ReviewOutcome | None:
        """Record a spaced-repetition review result (dashboard entry point).

        Delegates to the same `record_review_result` service the
        `record_review` agent tool uses. Returns `None` when `quest_id` has
        no completion record to review.
        """
        return self._run(
            record_review_result(
                self._db,
                user_id,
                quest_id,
                success=success,
                hints_used=hints_used,
                next_review_in_days=next_review_in_days,
            )
        )

    def add_practice_event(
        self,
        user_id: str,
        quest_id: str,
        pattern_id: str,
        event_type: str,
        success: bool = True,
        time_minutes: int | None = None,
        hints_used: int = 0,
        event_date=None,
    ) -> str:
        """Append a solve/review event."""
        return self._run(
            self._db.add_practice_event(
                user_id,
                quest_id,
                pattern_id,
                event_type,
                success,
                time_minutes,
                hints_used,
                event_date,
            )
        )

    def get_practice_events(
        self, user_id: str = "default", since=None
    ) -> list[PracticeEvent]:
        """Get practice events for a user, oldest first."""
        return self._run(self._db.get_practice_events(user_id, since))

    # ==================== Concept Understanding Operations ====================

    def get_concept_understanding(
        self, user_id: str, pattern_id: str, concept: str
    ) -> ConceptUnderstanding | None:
        """Get understanding record for a specific concept."""
        return self._run(
            self._db.get_concept_understanding(user_id, pattern_id, concept)
        )

    def get_pattern_concepts(
        self, user_id: str, pattern_id: str
    ) -> list[ConceptUnderstanding]:
        """Get all concept understanding records for a pattern."""
        return self._run(self._db.get_pattern_concepts(user_id, pattern_id))

    def get_all_concepts(self, user_id: str = "default") -> list[ConceptUnderstanding]:
        """Get all concept understanding records for a user."""
        return self._run(self._db.get_all_concepts(user_id))

    def upsert_concept_understanding(self, concept: ConceptUnderstanding) -> None:
        """Create or update concept understanding."""
        self._run(self._db.upsert_concept_understanding(concept))

    # ==================== Mistakes Operations ====================

    def add_mistake(
        self,
        user_id: str,
        quest_id: str,
        pattern_id: str,
        mistake_type: str,
        description: str,
        lesson_learned: str | None = None,
    ) -> str:
        """Add a mistake, incrementing recurrence if same type exists for pattern."""
        return self._run(
            self._db.add_mistake(
                user_id, quest_id, pattern_id, mistake_type, description, lesson_learned
            )
        )

    def get_recent_mistakes(self, user_id: str, limit: int = 5) -> list[dict]:
        """Get most recent mistakes."""
        return self._run(self._db.get_recent_mistakes(user_id, limit))

    def get_pattern_mistakes(self, user_id: str, pattern_id: str) -> list[dict]:
        """Get all mistakes for a specific pattern."""
        return self._run(self._db.get_pattern_mistakes(user_id, pattern_id))

    def get_all_mistakes(self, user_id: str = "default") -> list[dict]:
        """Get all mistakes for a user."""
        return self._run(self._db.get_all_mistakes(user_id))

    def get_recurring_mistake_types(self, user_id: str) -> list[dict]:
        """Get mistake types that occur 2+ times."""
        return self._run(self._db.get_recurring_mistake_types(user_id))

    # ==================== Daily Logs Operations ====================

    def upsert_daily_log(
        self,
        user_id: str,
        problems_delta: int = 0,
        time_delta_mins: int = 0,
        hints_delta: int = 0,
        pattern_worked: str | None = None,
    ) -> None:
        """Update or create today's daily log."""
        self._run(
            self._db.upsert_daily_log(
                user_id, problems_delta, time_delta_mins, hints_delta, pattern_worked
            )
        )

    def get_weekly_activity(self, user_id: str) -> dict:
        """Get activity summary for current week."""
        return self._run(self._db.get_weekly_activity(user_id))

    # ==================== Milestones Operations ====================

    def add_milestone(
        self,
        user_id: str,
        milestone_type: str,
        description: str,
        pattern_id: str | None = None,
        quest_id: str | None = None,
    ) -> str:
        """Add a milestone achievement."""
        return self._run(
            self._db.add_milestone(
                user_id, milestone_type, description, pattern_id, quest_id
            )
        )

    def get_recent_milestones(self, user_id: str, days: int = 7) -> list[dict]:
        """Get milestones achieved in last N days."""
        return self._run(self._db.get_recent_milestones(user_id, days))

    # ==================== Teaching History Operations ====================

    def record_teaching(
        self,
        user_id: str,
        pattern_id: str,
        concept: str,
        student_response: str = "unknown",
    ) -> None:
        """Record that a concept was taught, incrementing count if exists."""
        self._run(
            self._db.record_teaching(user_id, pattern_id, concept, student_response)
        )

    def get_teaching_history(
        self, user_id: str, pattern_id: str | None = None
    ) -> list[dict]:
        """Get teaching history, optionally filtered by pattern."""
        return self._run(self._db.get_teaching_history(user_id, pattern_id))

    # ==================== Student Context Query Methods ====================

    def get_struggling_concepts(self, user_id: str) -> list[dict]:
        """Get concepts where student is struggling."""
        return self._run(self._db.get_struggling_concepts(user_id))

    def get_mastered_concepts(self, user_id: str) -> list[dict]:
        """Get concepts that student has mastered."""
        return self._run(self._db.get_mastered_concepts(user_id))
