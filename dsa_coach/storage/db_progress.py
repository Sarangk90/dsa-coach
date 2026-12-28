"""Progress figures that are counted from the practice history."""

from __future__ import annotations

from datetime import datetime

import aiosqlite


class ProgressMixin:
    """Mixin providing counts and dates. It stores nothing.

    The old ``pattern_progress`` table is still in the database, but nothing
    reads it or writes to it.
    """

    @property
    def conn(self) -> aiosqlite.Connection:
        raise NotImplementedError

    async def get_last_practised(self, user_id: str = "default") -> dict[str, datetime]:
        """Return when each pattern was last practised. A claim is not practice."""
        async with self.conn.execute(
            """
            SELECT pattern_id, MAX(event_date) FROM practice_events
            WHERE user_id = ? AND credit IS NOT 'self_reported'
            GROUP BY pattern_id
            """,
            (user_id,),
        ) as cursor:
            return {row[0]: datetime.fromisoformat(row[1]) async for row in cursor}

    async def get_total_quests_completed(self, user_id: str = "default") -> int:
        """Count solved problems on all tracks (source of truth)."""
        async with self.conn.execute(
            "SELECT COUNT(*) FROM quest_completions WHERE user_id = ? AND success = 1",
            (user_id,),
        ) as cursor:
            row = await cursor.fetchone()
            return row[0] if row else 0
