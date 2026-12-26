"""Learning evidence (``attempts``) database operations mixin."""

from __future__ import annotations

import contextlib
import json
from collections.abc import AsyncIterator

import aiosqlite

from .models import Attempt

ATTEMPTS_SQL = (
    """
    CREATE TABLE IF NOT EXISTS attempts (
      id TEXT PRIMARY KEY,              -- reviews and mocks: the existing slot key
      user_id TEXT NOT NULL,
      session_id TEXT,
      quest_id TEXT NOT NULL,
      source TEXT NOT NULL,
      kind TEXT NOT NULL,               -- practice | review | mock
      status TEXT NOT NULL,             -- open | finished
      outcome TEXT,                     -- progressed | shaky | missed | self_reported
      was_blind INTEGER NOT NULL DEFAULT 0,
      solutions_shown TEXT NOT NULL DEFAULT '[]',
      explanation TEXT NOT NULL DEFAULT '{}',
      passed_at TEXT,
      passed_independent INTEGER,
      draft_code TEXT,                  -- latest run of changed code
      started_at TEXT NOT NULL,
      finished_at TEXT
    )
    """,
    """
    CREATE UNIQUE INDEX IF NOT EXISTS one_open_practice
      ON attempts(user_id, quest_id) WHERE kind='practice' AND status='open'
    """,
    "CREATE INDEX IF NOT EXISTS idx_attempts_quest ON attempts(user_id, quest_id)",
)

_COLUMNS = tuple(Attempt.model_fields)


def _to_row(attempt: Attempt) -> list:
    values = attempt.model_dump(mode="json")
    for column in ("solutions_shown", "explanation"):
        values[column] = json.dumps(values[column])
    return [values[column] for column in _COLUMNS]


def _from_row(row: aiosqlite.Row) -> Attempt:
    values = dict(row)
    for column in ("solutions_shown", "explanation"):
        values[column] = json.loads(values[column])
    return Attempt(**values)


class AttemptMixin:
    """Mixin providing storage for attempts. The rules live in ``domain.credit``."""

    @property
    def conn(self) -> aiosqlite.Connection:
        raise NotImplementedError

    async def _commit_if_needed(self) -> None:
        await self.conn.commit()

    @contextlib.asynccontextmanager
    async def _write_guard(self) -> AsyncIterator[None]:
        yield

    async def get_attempt(self, attempt_id: str) -> Attempt | None:
        """Get one attempt by ID."""
        async with self.conn.execute(
            "SELECT * FROM attempts WHERE id = ?", (attempt_id,)
        ) as cursor:
            row = await cursor.fetchone()
        return _from_row(row) if row else None

    async def get_attempts(
        self, user_id: str, quest_id: str | None = None
    ) -> list[Attempt]:
        """Get a learner's attempts, oldest first."""
        query, params = "SELECT * FROM attempts WHERE user_id = ?", [user_id]
        if quest_id is not None:
            query += " AND quest_id = ?"
            params.append(quest_id)
        async with self.conn.execute(
            f"{query} ORDER BY started_at, rowid", params
        ) as cursor:
            return [_from_row(row) async for row in cursor]

    async def get_open_practice(self, user_id: str, quest_id: str) -> Attempt | None:
        """Get the open practice attempt of a problem. There is at most one."""
        async with self.conn.execute(
            "SELECT * FROM attempts WHERE user_id = ? AND quest_id = ? "
            "AND kind = 'practice' AND status = 'open'",
            (user_id, quest_id),
        ) as cursor:
            row = await cursor.fetchone()
        return _from_row(row) if row else None

    async def insert_attempt(self, attempt: Attempt) -> None:
        """Insert a new attempt. Raises ``IntegrityError`` on a second open one."""
        marks = ", ".join("?" * len(_COLUMNS))
        async with self._write_guard():
            await self.conn.execute(
                f"INSERT INTO attempts ({', '.join(_COLUMNS)}) VALUES ({marks})",
                _to_row(attempt),
            )
            await self._commit_if_needed()

    async def update_attempt(self, attempt: Attempt) -> None:
        """Save every field of an existing attempt."""
        fields = ", ".join(f"{column} = ?" for column in _COLUMNS)
        async with self._write_guard():
            await self.conn.execute(
                f"UPDATE attempts SET {fields} WHERE id = ?",
                [*_to_row(attempt), attempt.id],
            )
            await self._commit_if_needed()
