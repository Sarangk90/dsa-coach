"""SQLite database wrapper for DSA Coach.

Provides async database operations with automatic migrations.
The Database class composes domain-specific mixins for a clean public API.
"""

import uuid
from pathlib import Path

import aiosqlite

from .db_learning import LearningMixin
from .db_profiles import ProfileMixin
from .db_progress import ProgressMixin
from .db_quests import QuestMixin
from .db_sessions import SessionMixin
from .schema import SCHEMA_SQL

# Default database path
DEFAULT_DB_PATH = Path(__file__).parent.parent.parent / "coach.db"

# Schema version for migrations
SCHEMA_VERSION = (
    5  # v5: Added UNIQUE constraints for idempotency + derived stats methods
)


class Database(SessionMixin, ProfileMixin, ProgressMixin, QuestMixin, LearningMixin):
    """Async SQLite database wrapper with connection pooling."""

    def __init__(self, db_path: Path | str = DEFAULT_DB_PATH):
        self.db_path = Path(db_path)
        self._connection: aiosqlite.Connection | None = None

    async def connect(self) -> None:
        """Open database connection and ensure schema exists."""
        self._connection = await aiosqlite.connect(self.db_path)
        self._connection.row_factory = aiosqlite.Row
        await self._ensure_schema()

    async def close(self) -> None:
        """Close database connection."""
        if self._connection:
            await self._connection.close()
            self._connection = None

    async def __aenter__(self) -> "Database":
        await self.connect()
        return self

    async def __aexit__(self, _exc_type, _exc_val, _exc_tb) -> None:
        await self.close()

    @property
    def conn(self) -> aiosqlite.Connection:
        """Get active connection, raising if not connected."""
        if not self._connection:
            raise RuntimeError("Database not connected. Call connect() first.")
        return self._connection

    async def _ensure_schema(self) -> None:
        """Create tables if they don't exist."""
        await self.conn.executescript(SCHEMA_SQL)
        await self.conn.commit()

        # Migration: Add thinking column if it doesn't exist (for existing DBs)
        await self._migrate_add_thinking_column()
        await self._migrate_add_interview_date()
        await self._migrate_seed_practice_events()

    async def _migrate_add_thinking_column(self) -> None:
        """Add thinking and thinking_signature columns to messages table if missing."""
        # Check if columns exist
        async with self.conn.execute("PRAGMA table_info(messages)") as cursor:
            columns = [row["name"] async for row in cursor]

        if "thinking" not in columns:
            await self.conn.execute("ALTER TABLE messages ADD COLUMN thinking TEXT")
        if "thinking_signature" not in columns:
            await self.conn.execute(
                "ALTER TABLE messages ADD COLUMN thinking_signature TEXT"
            )
        await self.conn.commit()

        # Run confidence -> progress migration
        await self._migrate_confidence_to_progress()

    async def _migrate_add_interview_date(self) -> None:
        """Add nullable interview_date column to user_profiles if missing."""
        async with self.conn.execute("PRAGMA table_info(user_profiles)") as cursor:
            columns = [row["name"] async for row in cursor]
        if "interview_date" not in columns:
            await self.conn.execute(
                "ALTER TABLE user_profiles ADD COLUMN interview_date TEXT"
            )
            await self.conn.commit()

    async def _migrate_seed_practice_events(self) -> None:
        """One-time backfill of practice_events from quest_completions.

        Idempotent: only seeds when practice_events is empty. Seeds one 'solve'
        event per completion and one 'review' event for the most recent review
        (older reviews were never stored). Seeded reviews assume success=1.
        """
        async with self.conn.execute(
            "SELECT COUNT(*) AS n FROM practice_events"
        ) as cursor:
            row = await cursor.fetchone()
            if row is not None and row["n"] > 0:
                return

        async with self.conn.execute(
            """
            SELECT user_id, quest_id, pattern_id, completed_at, time_minutes,
                   hints_used, success, review_count, last_reviewed
            FROM quest_completions
            """
        ) as cursor:
            rows = [dict(r) async for r in cursor]

        for r in rows:
            await self.conn.execute(
                """
                INSERT INTO practice_events
                    (id, user_id, quest_id, pattern_id, event_type, event_date,
                     success, time_minutes, hints_used)
                VALUES (?, ?, ?, ?, 'solve', ?, ?, ?, ?)
                """,
                (
                    str(uuid.uuid4()),
                    r["user_id"],
                    r["quest_id"],
                    r["pattern_id"],
                    r["completed_at"],
                    r["success"],
                    r["time_minutes"],
                    r["hints_used"],
                ),
            )
            if r["review_count"] and r["last_reviewed"]:
                await self.conn.execute(
                    """
                    INSERT INTO practice_events
                        (id, user_id, quest_id, pattern_id, event_type, event_date,
                         success, time_minutes, hints_used)
                    VALUES (?, ?, ?, ?, 'review', ?, 1, NULL, 0)
                    """,
                    (
                        str(uuid.uuid4()),
                        r["user_id"],
                        r["quest_id"],
                        r["pattern_id"],
                        r["last_reviewed"],
                    ),
                )
        await self.conn.commit()

    async def _migrate_confidence_to_progress(self) -> None:
        """Rename 'confidence' column to 'progress' in pattern_progress table.

        SQLite doesn't support ALTER TABLE RENAME COLUMN in older versions,
        so we check if the old column exists and add the new one if needed.
        """
        async with self.conn.execute("PRAGMA table_info(pattern_progress)") as cursor:
            columns = [row["name"] async for row in cursor]

        # If 'confidence' exists but 'progress' doesn't, we need to migrate
        if "confidence" in columns and "progress" not in columns:
            # Add the new column
            await self.conn.execute(
                "ALTER TABLE pattern_progress ADD COLUMN progress INTEGER NOT NULL DEFAULT 0"
            )
            # Copy data from old column to new
            await self.conn.execute("UPDATE pattern_progress SET progress = confidence")
            await self.conn.commit()

        # Create the progress index (after migration ensures column exists)
        await self.conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_pattern_progress_progress ON pattern_progress(progress)"
        )
        await self.conn.commit()
