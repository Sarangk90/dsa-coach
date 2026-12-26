"""Quest completion database operations mixin."""

from __future__ import annotations

import contextlib
import uuid
from collections.abc import AsyncIterator
from datetime import datetime

import aiosqlite

from .models import PracticeEvent, QuestCompletion


class QuestMixin:
    """Mixin providing quest completion CRUD operations."""

    @property
    def conn(self) -> aiosqlite.Connection:
        raise NotImplementedError

    async def _commit_if_needed(self) -> None:
        await self.conn.commit()

    @contextlib.asynccontextmanager
    async def _write_guard(self) -> AsyncIterator[None]:
        yield

    async def get_quest_completion(
        self, user_id: str, quest_id: str
    ) -> QuestCompletion | None:
        """Get completion record for a quest."""
        async with self.conn.execute(
            "SELECT * FROM quest_completions WHERE user_id = ? AND quest_id = ?",
            (user_id, quest_id),
        ) as cursor:
            row = await cursor.fetchone()
            if row:
                return self._row_to_quest_completion(row)
            return None

    async def get_completed_quests(
        self, user_id: str = "default", pattern_id: str | None = None
    ) -> list[QuestCompletion]:
        """Get all completed quests, optionally filtered by pattern."""
        query = "SELECT * FROM quest_completions WHERE user_id = ?"
        params: list = [user_id]
        if pattern_id:
            query += " AND pattern_id = ?"
            params.append(pattern_id)
        query += " ORDER BY completed_at DESC"

        completions = []
        async with self.conn.execute(query, params) as cursor:
            async for row in cursor:
                completions.append(self._row_to_quest_completion(row))
        return completions

    async def get_due_reviews(self, user_id: str = "default") -> list[QuestCompletion]:
        """Get quests due for spaced repetition review.

        Includes both:
        - Previously reviewed quests where next review date has passed
        - First-time reviews (never reviewed, but completion date + interval has passed)
        """
        today = datetime.now().date().isoformat()
        completions = []
        async with self.conn.execute(
            """
            SELECT * FROM quest_completions
            WHERE user_id = ? AND (
                (last_reviewed IS NOT NULL
                 AND date(last_reviewed, '+' || next_review_in || ' days') <= date(?))
                OR
                (last_reviewed IS NULL
                 AND date(completed_at, '+' || next_review_in || ' days') <= date(?))
            )
            ORDER BY COALESCE(last_reviewed, completed_at)
            """,
            (user_id, today, today),
        ) as cursor:
            async for row in cursor:
                completions.append(self._row_to_quest_completion(row))
        return completions

    async def upsert_quest_completion(self, completion: QuestCompletion) -> None:
        """Create or update quest completion."""
        completion.id = f"{completion.user_id}_{completion.quest_id}"
        async with self._write_guard():
            await self.conn.execute(
                """
                INSERT INTO quest_completions (
                    id, user_id, quest_id, pattern_id, completed_at, time_minutes,
                    hints_used, success, review_count, last_reviewed, next_review_in,
                    stability_days, peak_stability_days
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(user_id, quest_id) DO UPDATE SET
                    completed_at = excluded.completed_at,
                    time_minutes = excluded.time_minutes,
                    hints_used = excluded.hints_used,
                    success = excluded.success,
                    review_count = excluded.review_count,
                    last_reviewed = excluded.last_reviewed,
                    next_review_in = excluded.next_review_in,
                    stability_days = excluded.stability_days,
                    peak_stability_days = excluded.peak_stability_days
                """,
                (
                    completion.id,
                    completion.user_id,
                    completion.quest_id,
                    completion.pattern_id,
                    completion.completed_at.isoformat(),
                    completion.time_minutes,
                    completion.hints_used,
                    1 if completion.success else 0,
                    completion.review_count,
                    completion.last_reviewed.isoformat()
                    if completion.last_reviewed
                    else None,
                    completion.next_review_in,
                    completion.stability_days,
                    completion.peak_stability_days,
                ),
            )
            await self._commit_if_needed()

    async def add_practice_event(
        self,
        user_id: str,
        quest_id: str,
        pattern_id: str,
        event_type: str,
        success: bool = True,
        time_minutes: int | None = None,
        hints_used: int = 0,
        event_date: datetime | None = None,
        assistance_tracked: bool = False,
        was_blind: bool | None = None,
        recognition_recorded: bool = False,
        credit: str | None = None,
        attempt_id: str | None = None,
    ) -> str:
        """Append a solve/review event. Returns the new event id."""
        event_id = str(uuid.uuid4())
        when = event_date or datetime.now()
        async with self._write_guard():
            await self.conn.execute(
                """
                INSERT INTO practice_events
                    (id, user_id, quest_id, pattern_id, event_type, event_date,
                     success, time_minutes, hints_used, assistance_tracked,was_blind,recognition_recorded,
                     credit, attempt_id)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    event_id,
                    user_id,
                    quest_id,
                    pattern_id,
                    event_type,
                    when.isoformat(),
                    1 if success else 0,
                    time_minutes,
                    hints_used,
                    1 if assistance_tracked else 0,
                    was_blind,
                    recognition_recorded,
                    credit,
                    attempt_id,
                ),
            )
            await self._commit_if_needed()
        return event_id

    async def get_practice_events(
        self, user_id: str = "default", since: datetime | None = None
    ) -> list[PracticeEvent]:
        """Get practice events for a user, oldest first."""
        query = "SELECT * FROM practice_events WHERE user_id = ?"
        params: list = [user_id]
        if since is not None:
            query += " AND event_date >= ?"
            params.append(since.isoformat())
        query += " ORDER BY event_date"

        events: list[PracticeEvent] = []
        async with self.conn.execute(query, params) as cursor:
            async for row in cursor:
                keys = set(row.keys())
                events.append(
                    PracticeEvent(
                        id=row["id"],
                        user_id=row["user_id"],
                        quest_id=row["quest_id"],
                        pattern_id=row["pattern_id"],
                        event_type=row["event_type"],
                        event_date=datetime.fromisoformat(row["event_date"]),
                        success=bool(row["success"]),
                        time_minutes=row["time_minutes"],
                        hints_used=row["hints_used"],
                        was_blind=row["was_blind"],
                        recognition_recorded=row["recognition_recorded"],
                        assistance_tracked=(
                            bool(row["assistance_tracked"])
                            if "assistance_tracked" in keys
                            else False
                        ),
                        credit=row["credit"] if "credit" in keys else None,
                        attempt_id=row["attempt_id"] if "attempt_id" in keys else None,
                    )
                )
        return events

    def _row_to_quest_completion(self, row: aiosqlite.Row) -> QuestCompletion:
        """Convert database row to QuestCompletion model."""
        keys = set(row.keys())
        return QuestCompletion(
            id=row["id"],
            user_id=row["user_id"],
            quest_id=row["quest_id"],
            pattern_id=row["pattern_id"],
            completed_at=datetime.fromisoformat(row["completed_at"]),
            time_minutes=row["time_minutes"],
            hints_used=row["hints_used"],
            success=bool(row["success"]),
            review_count=row["review_count"],
            last_reviewed=datetime.fromisoformat(row["last_reviewed"])
            if row["last_reviewed"]
            else None,
            next_review_in=row["next_review_in"],
            stability_days=(
                float(row["stability_days"])
                if "stability_days" in keys and row["stability_days"] is not None
                else 2.0
            ),
            peak_stability_days=(
                float(row["peak_stability_days"])
                if "peak_stability_days" in keys
                and row["peak_stability_days"] is not None
                else 2.0
            ),
        )
