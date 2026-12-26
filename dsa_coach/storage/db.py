"""SQLite database wrapper for DSA Coach.

Provides async database operations with automatic migrations.
The Database class composes domain-specific mixins for a clean public API.
"""

import asyncio
import contextlib
import contextvars
import shutil
import uuid
from collections.abc import AsyncIterator
from datetime import datetime
from pathlib import Path

import aiosqlite

from ..curriculum import (
    count_total_quests_for_pattern,
    resolve_canonical_quest_id,
)
from .db_attempts import ATTEMPTS_SQL, AttemptMixin
from .db_learning import LearningMixin
from .db_profiles import ProfileMixin
from .db_progress import ProgressMixin
from .db_quests import QuestMixin
from .db_sessions import SessionMixin
from .schema import SCHEMA_SQL

# Default database path
DEFAULT_DB_PATH = Path(__file__).parent.parent.parent / "coach.db"

# Schema version for migrations.
# v6: canonicalize quest IDs (lossless merge) + resync pattern_progress cache.
# v7: redeemable progress (clean review restores full points).
# v8: pattern_takeaways, practice_events.assistance_tracked, messages.turn_id & tool_use_id.
# v9: FSRS memory stability columns on quest_completions + pattern_recognition_stats.
# v10: attempt_receipts, practice_events.was_blind, warmup_closed_date.
# v11: attempts (learning evidence), practice_events.credit & attempt_id.
SCHEMA_VERSION = 11

_TX_DEPTH: contextvars.ContextVar[int] = contextvars.ContextVar(
    "dsa_coach_tx_depth", default=0
)


class Database(
    SessionMixin,
    ProfileMixin,
    ProgressMixin,
    QuestMixin,
    LearningMixin,
    AttemptMixin,
):
    """Async SQLite database wrapper with WAL concurrency and atomic transactions."""

    def __init__(self, db_path: Path | str = DEFAULT_DB_PATH):
        self.db_path = Path(db_path)
        self._connection: aiosqlite.Connection | None = None
        self._tx_lock = asyncio.Lock()

    async def connect(self) -> None:
        """Open database connection, configure SQLite pragmas, and ensure schema exists."""
        self._connection = await aiosqlite.connect(self.db_path)
        self._connection.row_factory = aiosqlite.Row
        await self._configure_pragmas()
        await self._ensure_schema()

    async def _configure_pragmas(self) -> None:
        """Configure SQLite durability, foreign keys, and concurrency pragmas."""
        await self.conn.execute("PRAGMA foreign_keys = ON")
        await self.conn.execute("PRAGMA busy_timeout = 5000")
        if str(self.db_path) != ":memory:":
            await self.conn.execute("PRAGMA journal_mode = WAL")
            await self.conn.execute("PRAGMA synchronous = NORMAL")

    async def _commit_if_needed(self) -> None:
        """Commit immediately unless inside an explicit ``transaction()`` block."""
        if _TX_DEPTH.get() == 0:
            await self.conn.commit()

    @contextlib.asynccontextmanager
    async def _write_guard(self) -> AsyncIterator[None]:
        """Serialize standalone writes against active ``transaction()`` blocks.

        When called inside an outer ``transaction()`` in the same task, this is
        a zero-cost re-entrant pass-through. Otherwise it acquires ``_tx_lock``
        so concurrent requests never slip writes into another task's transaction.
        """
        if _TX_DEPTH.get() > 0:
            yield
            return
        async with self._tx_lock:
            yield

    @contextlib.asynccontextmanager
    async def transaction(self) -> AsyncIterator[None]:
        """Run a multi-statement mutation inside an atomic ``BEGIN IMMEDIATE`` transaction.

        Re-entrant within the same asyncio Task via ContextVar, while strictly
        serialized across concurrent tasks via ``_tx_lock``.
        """
        depth = _TX_DEPTH.get()
        if depth > 0:
            token = _TX_DEPTH.set(depth + 1)
            try:
                yield
            finally:
                _TX_DEPTH.reset(token)
            return

        async with self._tx_lock:
            if self.conn.in_transaction:
                await self.conn.commit()
            await self.conn.execute("BEGIN IMMEDIATE")
            token = _TX_DEPTH.set(1)
            try:
                yield
            except BaseException:
                _TX_DEPTH.reset(token)
                await self.conn.rollback()
                raise
            else:
                _TX_DEPTH.reset(token)
                await self.conn.commit()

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
        await self._run_versioned_migrations()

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

    # ==================== Versioned, backed-up migrations ====================

    async def _get_schema_version(self) -> int:
        """Return the highest recorded schema version (0 if none)."""
        async with self.conn.execute(
            "SELECT COALESCE(MAX(version), 0) FROM schema_version"
        ) as cursor:
            row = await cursor.fetchone()
            return int(row[0]) if row and row[0] is not None else 0

    async def _set_schema_version(self, version: int) -> None:
        """Record the applied schema version (single-row table)."""
        await self.conn.execute("DELETE FROM schema_version")
        await self.conn.execute(
            "INSERT INTO schema_version (version) VALUES (?)", (version,)
        )
        await self.conn.commit()

    async def _backup_database(self, tag: str) -> Path | None:
        """Snapshot the DB before a mutating migration.

        Snapshots any real on-disk database that already contains user data
        (including session-only DBs), skipping fresh/empty and in-memory DBs.
        Uses SQLite's WAL-safe atomic ``VACUUM INTO`` when available.
        """
        if str(self.db_path) == ":memory:":
            return None

        async with self.conn.execute(
            "SELECT "
            "(SELECT COUNT(*) FROM quest_completions) "
            "+ (SELECT COUNT(*) FROM pattern_progress) "
            "+ (SELECT COUNT(*) FROM sessions) "
            "+ (SELECT COUNT(*) FROM messages) "
            "+ (SELECT COUNT(*) FROM user_profiles) "
            "+ (SELECT COUNT(*) FROM mistakes)"
        ) as cursor:
            row = await cursor.fetchone()
        if not row or not row[0]:
            return None

        backups_dir = self.db_path.parent / "backups"
        backups_dir.mkdir(parents=True, exist_ok=True)
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        target = backups_dir / f"{self.db_path.name}.{tag}.{timestamp}.bak"

        await self.conn.commit()
        try:
            await self.conn.execute("VACUUM INTO ?", (str(target),))
        except Exception:
            # Fallback: file copy after checkpointing WAL frames.
            with contextlib.suppress(Exception):
                await self.conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            shutil.copy2(self.db_path, target)
        return target

    async def _run_versioned_migrations(self) -> None:
        """Run one-time data-integrity migrations, backing up first.

        Each schema version is gated individually so upgrading from v7 -> v8
        never re-runs v6/v7 migrations.
        """
        current = await self._get_schema_version()
        if current >= SCHEMA_VERSION:
            return

        await self._backup_database(f"v{SCHEMA_VERSION}_premigrate")
        if current < 7:
            await self._migrate_canonicalize_quest_ids()
            await self._migrate_resync_pattern_progress()
        if current < 8:
            await self._migrate_v8_browser_studio()
        if current < 9:
            await self._migrate_v9_memory_decay()
        if current < 10:
            async with self.transaction():
                await self._migrate_studio_attempts()
        if current < 11:
            async with self.transaction():
                await self._migrate_v11_attempts()
        await self._set_schema_version(SCHEMA_VERSION)

    async def _migrate_studio_attempts(self) -> None:
        for table, column, definition in (
            ("practice_events", "was_blind", "INTEGER"),
            ("practice_events", "recognition_recorded", "INTEGER NOT NULL DEFAULT 0"),
            ("user_profiles", "warmup_closed_date", "TEXT"),
        ):
            async with self.conn.execute(f"PRAGMA table_info({table})") as cursor:
                if column not in {row["name"] for row in await cursor.fetchall()}:
                    await self.conn.execute(
                        f"ALTER TABLE {table} ADD COLUMN {column} {definition}"
                    )
        await self.conn.execute("""CREATE TABLE IF NOT EXISTS attempt_receipts (
            user_id TEXT NOT NULL, operation TEXT NOT NULL, attempt_key TEXT NOT NULL,
            outcome TEXT NOT NULL, result TEXT NOT NULL, created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY(user_id, operation, attempt_key))""")

    async def _migrate_v11_attempts(self) -> None:
        """Additive v11 migration: learning evidence. Old rows do not change.

        Runs one statement at a time: ``executescript`` would commit and break
        the rollback of the surrounding transaction.
        """
        for statement in ATTEMPTS_SQL:
            await self.conn.execute(statement)
        async with self.conn.execute("PRAGMA table_info(practice_events)") as cursor:
            columns = {row["name"] for row in await cursor.fetchall()}
        for column in ("credit", "attempt_id"):
            if column not in columns:
                await self.conn.execute(
                    f"ALTER TABLE practice_events ADD COLUMN {column} TEXT"
                )

    async def _migrate_v8_browser_studio(self) -> None:
        """Additive v8 migration: pattern_takeaways, assistance_tracked, turn/tool_use IDs."""
        await self.conn.execute(
            """
            CREATE TABLE IF NOT EXISTS pattern_takeaways (
                id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL DEFAULT 'default',
                pattern_id TEXT NOT NULL,
                session_id TEXT,
                takeaway TEXT NOT NULL,
                pitfall TEXT,
                created_at TEXT NOT NULL
            )
            """
        )
        await self.conn.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_pattern_takeaways_pattern
                ON pattern_takeaways(user_id, pattern_id)
            """
        )

        async with self.conn.execute("PRAGMA table_info(practice_events)") as cur:
            pe_cols = {row["name"] async for row in cur}
        if "assistance_tracked" not in pe_cols:
            await self.conn.execute(
                "ALTER TABLE practice_events ADD COLUMN assistance_tracked INTEGER NOT NULL DEFAULT 0"
            )

        async with self.conn.execute("PRAGMA table_info(messages)") as cur:
            msg_cols = {row["name"] async for row in cur}
        if "turn_id" not in msg_cols:
            await self.conn.execute("ALTER TABLE messages ADD COLUMN turn_id TEXT")
        if "tool_use_id" not in msg_cols:
            await self.conn.execute("ALTER TABLE messages ADD COLUMN tool_use_id TEXT")

        await self.conn.commit()

    async def _migrate_v9_memory_decay(self) -> None:
        """Additive v9 migration: FSRS stability columns + recognition stats + backfill."""
        from collections import defaultdict

        from ..domain.memory_decay import estimate_stability_from_history

        async with self.conn.execute("PRAGMA table_info(quest_completions)") as cur:
            qc_cols = {row["name"] async for row in cur}
        if "stability_days" not in qc_cols:
            await self.conn.execute(
                "ALTER TABLE quest_completions ADD COLUMN stability_days REAL NOT NULL DEFAULT 2.0"
            )
        if "peak_stability_days" not in qc_cols:
            await self.conn.execute(
                "ALTER TABLE quest_completions ADD COLUMN peak_stability_days REAL NOT NULL DEFAULT 2.0"
            )

        await self.conn.execute(
            """
            CREATE TABLE IF NOT EXISTS pattern_recognition_stats (
                id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL DEFAULT 'default',
                pattern_id TEXT NOT NULL,
                attempts INTEGER NOT NULL DEFAULT 0,
                passes INTEGER NOT NULL DEFAULT 0,
                stability_days REAL NOT NULL DEFAULT 2.0,
                peak_stability_days REAL NOT NULL DEFAULT 2.0,
                last_tested TEXT,
                UNIQUE(user_id, pattern_id)
            )
            """
        )
        await self.conn.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_pattern_recognition_user
                ON pattern_recognition_stats(user_id)
            """
        )

        # Deterministically backfill (stability_days, peak_stability_days) from
        # existing completions + practice_events without mutating any historical timestamps.
        async with self.conn.execute("SELECT * FROM quest_completions") as cur:
            completion_rows = [self._row_to_quest_completion(r) async for r in cur]

        if completion_rows:
            events_by_key: dict[tuple[str, str], list] = defaultdict(list)
            user_ids = {c.user_id for c in completion_rows}
            for uid in user_ids:
                for ev in await self.get_practice_events(uid):
                    events_by_key[(ev.user_id, ev.quest_id)].append(ev)

            for comp in completion_rows:
                evs = events_by_key.get((comp.user_id, comp.quest_id), [])
                s_days, peak_days = estimate_stability_from_history(comp, evs)
                await self.conn.execute(
                    """
                    UPDATE quest_completions
                    SET stability_days = ?, peak_stability_days = ?
                    WHERE id = ?
                    """,
                    (s_days, peak_days, comp.id),
                )

        await self.conn.commit()

    @staticmethod
    def _merge_completion_rows(keep: dict, drop: dict) -> dict:
        """Merge two completion rows for the same problem, losslessly.

        Keeps the richest signal: earliest completion, most reviews, latest
        review, best (lowest) hint/time, and success if either succeeded.
        """

        def _earliest(a: str | None, b: str | None) -> str | None:
            vals = [v for v in (a, b) if v]
            return min(vals) if vals else None

        def _latest(a: str | None, b: str | None) -> str | None:
            vals = [v for v in (a, b) if v]
            return max(vals) if vals else None

        times = [t for t in (keep.get("time_minutes"), drop.get("time_minutes")) if t]
        keep_reviewed = keep.get("last_reviewed") or ""
        drop_reviewed = drop.get("last_reviewed") or ""
        if drop_reviewed > keep_reviewed:
            next_review_in = (
                drop.get("next_review_in") or keep.get("next_review_in") or 1
            )
        else:
            next_review_in = (
                keep.get("next_review_in") or drop.get("next_review_in") or 1
            )

        return {
            "completed_at": _earliest(keep["completed_at"], drop["completed_at"])
            or keep["completed_at"],
            "time_minutes": min(times) if times else None,
            "hints_used": min(keep.get("hints_used") or 0, drop.get("hints_used") or 0),
            "success": 1 if (keep.get("success") or drop.get("success")) else 0,
            "review_count": max(
                keep.get("review_count") or 0, drop.get("review_count") or 0
            ),
            "last_reviewed": _latest(
                keep.get("last_reviewed"), drop.get("last_reviewed")
            ),
            "next_review_in": next_review_in,
        }

    async def _migrate_canonicalize_quest_ids(self) -> None:
        """Rewrite alias quest IDs to canonical curriculum problem_id values.

        Fixes records created when tools accepted fuzzy aliases like
        ``course_schedule`` instead of ``graphs_course_schedule``. When a
        canonical row already exists, the two are MERGED losslessly (never
        blindly deleted) so no completion history is lost.
        """
        async with self.conn.execute("SELECT * FROM quest_completions") as cursor:
            rows = [dict(r) async for r in cursor]

        for row in rows:
            canonical = resolve_canonical_quest_id(row["quest_id"])
            if canonical == row["quest_id"]:
                continue

            async with self.conn.execute(
                "SELECT * FROM quest_completions WHERE user_id = ? AND quest_id = ?",
                (row["user_id"], canonical),
            ) as cursor:
                existing = await cursor.fetchone()

            if existing:
                merged = self._merge_completion_rows(dict(existing), row)
                await self.conn.execute(
                    """
                    UPDATE quest_completions
                    SET completed_at = ?, time_minutes = ?, hints_used = ?,
                        success = ?, review_count = ?, last_reviewed = ?,
                        next_review_in = ?
                    WHERE id = ?
                    """,
                    (
                        merged["completed_at"],
                        merged["time_minutes"],
                        merged["hints_used"],
                        merged["success"],
                        merged["review_count"],
                        merged["last_reviewed"],
                        merged["next_review_in"],
                        existing["id"],
                    ),
                )
                await self.conn.execute(
                    "DELETE FROM quest_completions WHERE id = ?", (row["id"],)
                )
            else:
                new_id = f"{row['user_id']}_{canonical}"
                await self.conn.execute(
                    "UPDATE quest_completions SET id = ?, quest_id = ? WHERE id = ?",
                    (new_id, canonical, row["id"]),
                )

            # Relabel related history (append-only tables keep all rows).
            for table in ("practice_events", "mistakes", "milestones"):
                await self.conn.execute(
                    f"UPDATE {table} SET quest_id = ? "
                    "WHERE user_id = ? AND quest_id = ?",
                    (canonical, row["user_id"], row["quest_id"]),
                )
            await self.conn.execute(
                "UPDATE sessions SET current_quest = ? "
                "WHERE user_id = ? AND current_quest = ?",
                (canonical, row["user_id"], row["quest_id"]),
            )

        await self.conn.commit()

    async def _migrate_resync_pattern_progress(self) -> None:
        """Resync pattern_progress cache from the source of truth.

        Recomputes ONLY derived cache fields (quests_completed, quests_total,
        progress) from quest_completions + the live curriculum. Never touches
        quest_completions. ``mastered`` is sticky (never downgraded) so an
        earned mastery is not lost when the curriculum grows.
        """
        async with self.conn.execute("SELECT * FROM pattern_progress") as cursor:
            rows = [dict(r) async for r in cursor]

        for row in rows:
            user_id = row["user_id"]
            pattern_id = row["pattern_id"]

            curriculum_total = count_total_quests_for_pattern(pattern_id)
            total = (
                curriculum_total if curriculum_total > 0 else (row["quests_total"] or 0)
            )

            stats = await self.get_derived_pattern_stats(
                user_id, pattern_id, quests_total=total
            )
            mastered = bool(row["mastered"]) or bool(stats["mastered"])

            await self.conn.execute(
                """
                UPDATE pattern_progress
                SET quests_completed = ?, quests_total = ?, progress = ?, mastered = ?
                WHERE id = ?
                """,
                (
                    stats["quests_completed"],
                    total,
                    stats["progress"],
                    1 if mastered else 0,
                    row["id"],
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
