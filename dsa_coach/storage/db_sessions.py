"""Session and Message database operations mixin."""

from __future__ import annotations

import contextlib
import json
import uuid
from collections.abc import AsyncIterator
from datetime import datetime
from typing import Any

import aiosqlite

from .models import Message, Session

_UNSET: Any = object()


class SessionMixin:
    """Mixin providing session and message CRUD operations."""

    @property
    def conn(self) -> aiosqlite.Connection:
        raise NotImplementedError

    async def _commit_if_needed(self) -> None:
        await self.conn.commit()

    @contextlib.asynccontextmanager
    async def _write_guard(self) -> AsyncIterator[None]:
        yield

    async def create_session(
        self,
        user_id: str = "default",
        session_type: str = "general",
        current_pattern: str | None = None,
        current_quest: str | None = None,
    ) -> Session:
        """Create a new coaching session."""
        now = datetime.now()
        session = Session(
            id=str(uuid.uuid4()),
            user_id=user_id,
            created_at=now,
            updated_at=now,
            current_pattern=current_pattern,
            current_quest=current_quest,
            session_type=session_type,
        )
        async with self._write_guard():
            await self.conn.execute(
                """
                INSERT INTO sessions (id, user_id, created_at, updated_at, current_pattern, current_quest, session_type, metadata)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    session.id,
                    session.user_id,
                    session.created_at.isoformat(),
                    session.updated_at.isoformat(),
                    session.current_pattern,
                    session.current_quest,
                    session.session_type,
                    json.dumps(session.metadata),
                ),
            )
            await self._commit_if_needed()
        return session

    async def get_session(self, session_id: str) -> Session | None:
        """Get a session by ID."""
        async with self.conn.execute(
            "SELECT * FROM sessions WHERE id = ?", (session_id,)
        ) as cursor:
            row = await cursor.fetchone()
            if row:
                return self._row_to_session(row)
            return None

    async def get_latest_session(self, user_id: str = "default") -> Session | None:
        """Get the most recent session for a user."""
        async with self.conn.execute(
            "SELECT * FROM sessions WHERE user_id = ? ORDER BY updated_at DESC LIMIT 1",
            (user_id,),
        ) as cursor:
            row = await cursor.fetchone()
            if row:
                return self._row_to_session(row)
            return None

    async def list_sessions(
        self,
        user_id: str = "default",
        limit: int = 10,
        exclude_session_id: str | None = None,
        include_empty: bool = False,
    ) -> list[dict]:
        """List recent sessions with preview info for /resume picker and browser drawer.

        A session is empty if it has no message and no practice work.
        """
        having_clause = (
            ""
            if include_empty
            else "HAVING COUNT(m.id) > 0 OR EXISTS (SELECT 1 FROM attempts a "
            "WHERE a.session_id = s.id AND a.kind = 'practice' "
            "AND (a.draft_code IS NOT NULL OR a.explanation != '{}'))"
        )
        query = f"""
            SELECT
                s.id,
                s.created_at,
                s.updated_at,
                s.session_type,
                s.current_pattern,
                s.current_quest,
                s.metadata,
                COUNT(m.id) as message_count,
                (SELECT content FROM messages m2
                 WHERE m2.session_id = s.id AND m2.role = 'user'
                 ORDER BY m2.created_at LIMIT 1) as first_message
            FROM sessions s
            LEFT JOIN messages m ON s.id = m.session_id
            WHERE s.user_id = ?
              AND (? IS NULL OR s.id != ?)
            GROUP BY s.id
            {having_clause}
            ORDER BY s.updated_at DESC
            LIMIT ?
        """
        sessions = []
        async with self.conn.execute(
            query, (user_id, exclude_session_id, exclude_session_id, limit)
        ) as cursor:
            async for row in cursor:
                sessions.append(
                    {
                        "id": row["id"],
                        "created_at": row["created_at"],
                        "updated_at": row["updated_at"],
                        "session_type": row["session_type"],
                        "current_pattern": row["current_pattern"],
                        "current_quest": row["current_quest"],
                        "metadata": json.loads(row["metadata"])
                        if row["metadata"]
                        else {},
                        "message_count": row["message_count"],
                        "first_message": row["first_message"],
                    }
                )
        return sessions

    async def update_session(self, session: Session) -> None:
        """Update a session."""
        session.updated_at = datetime.now()
        async with self._write_guard():
            await self.conn.execute(
                """
                UPDATE sessions SET
                    updated_at = ?, current_pattern = ?, current_quest = ?,
                    session_type = ?, metadata = ?
                WHERE id = ?
                """,
                (
                    session.updated_at.isoformat(),
                    session.current_pattern,
                    session.current_quest,
                    session.session_type,
                    json.dumps(session.metadata),
                    session.id,
                ),
            )
            await self._commit_if_needed()

    async def update_session_metadata(
        self, session_id: str, patch: dict[str, Any]
    ) -> Session | None:
        """Merge ``patch`` into session metadata without touching focus columns."""
        async with self._write_guard():
            existing = await self.get_session(session_id)
            if not existing:
                return None
            merged = dict(existing.metadata or {})
            merged.update(patch)
            now = datetime.now()
            await self.conn.execute(
                "UPDATE sessions SET metadata = ?, updated_at = ? WHERE id = ?",
                (json.dumps(merged), now.isoformat(), session_id),
            )
            await self._commit_if_needed()
            existing.metadata = merged
            existing.updated_at = now
            return existing

    async def update_session_focus(
        self,
        session_id: str,
        *,
        current_pattern: Any = _UNSET,
        current_quest: Any = _UNSET,
        session_type: str | None = None,
    ) -> Session | None:
        """Update only requested focus columns without touching metadata."""
        updates: list[str] = []
        params: list[Any] = []
        if current_pattern is not _UNSET:
            updates.append("current_pattern = ?")
            params.append(current_pattern)
        if current_quest is not _UNSET:
            updates.append("current_quest = ?")
            params.append(current_quest)
        if session_type is not None:
            updates.append("session_type = ?")
            params.append(session_type)
        if not updates:
            return await self.get_session(session_id)

        now = datetime.now()
        updates.append("updated_at = ?")
        params.append(now.isoformat())
        params.append(session_id)
        async with self._write_guard():
            await self.conn.execute(
                f"UPDATE sessions SET {', '.join(updates)} WHERE id = ?",
                params,
            )
            await self._commit_if_needed()
            return await self.get_session(session_id)

    def _row_to_session(self, row: aiosqlite.Row) -> Session:
        """Convert a database row to a Session model."""
        return Session(
            id=row["id"],
            user_id=row["user_id"],
            created_at=datetime.fromisoformat(row["created_at"]),
            updated_at=datetime.fromisoformat(row["updated_at"]),
            current_pattern=row["current_pattern"],
            current_quest=row["current_quest"],
            session_type=row["session_type"],
            metadata=json.loads(row["metadata"]),
        )

    # ==================== Message Operations ====================

    async def add_message(
        self,
        session_id: str,
        role: str,
        content: str,
        thinking: str | None = None,
        thinking_signature: str | None = None,
        tool_name: str | None = None,
        tool_args: dict | None = None,
        turn_id: str | None = None,
        tool_use_id: str | None = None,
    ) -> Message:
        """Add a message to a session."""
        message = Message(
            id=str(uuid.uuid4()),
            session_id=session_id,
            role=role,
            content=content,
            thinking=thinking,
            thinking_signature=thinking_signature,
            tool_name=tool_name,
            tool_args=tool_args,
            turn_id=turn_id,
            tool_use_id=tool_use_id,
            created_at=datetime.now(),
        )
        async with self._write_guard():
            await self.conn.execute(
                """
                INSERT INTO messages (
                    id, session_id, role, content, thinking, thinking_signature,
                    tool_name, tool_args, turn_id, tool_use_id, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    message.id,
                    message.session_id,
                    message.role,
                    message.content,
                    message.thinking,
                    message.thinking_signature,
                    message.tool_name,
                    json.dumps(message.tool_args)
                    if message.tool_args is not None
                    else None,
                    message.turn_id,
                    message.tool_use_id,
                    message.created_at.isoformat(),
                ),
            )
            await self._commit_if_needed()
        return message

    async def get_messages(
        self, session_id: str, limit: int | None = None
    ) -> list[Message]:
        """Get messages for a session, ordered by creation time."""
        params: list[object] = [session_id]
        if limit is not None:
            query = (
                "SELECT * FROM ("
                "SELECT * FROM messages WHERE session_id = ? "
                "ORDER BY created_at DESC LIMIT ?"
                ") ORDER BY created_at"
            )
            params.append(limit)
        else:
            query = "SELECT * FROM messages WHERE session_id = ? ORDER BY created_at"

        messages = []
        async with self.conn.execute(query, params) as cursor:
            async for row in cursor:
                messages.append(self._row_to_message(row))
        return messages

    async def get_messages_by_turn(
        self, session_id: str, turn_id: str
    ) -> list[Message]:
        """Get all messages belonging to a specific turn, ordered chronologically."""
        messages = []
        async with self.conn.execute(
            """
            SELECT * FROM messages
            WHERE session_id = ? AND turn_id = ?
            ORDER BY created_at
            """,
            (session_id, turn_id),
        ) as cursor:
            async for row in cursor:
                messages.append(self._row_to_message(row))
        return messages

    @staticmethod
    def _row_to_message(row: aiosqlite.Row) -> Message:
        """Convert a database row to a Message model defensively."""
        keys = set(row.keys())
        return Message(
            id=row["id"],
            session_id=row["session_id"],
            role=row["role"],
            content=row["content"],
            thinking=row["thinking"] if "thinking" in keys else None,
            thinking_signature=(
                row["thinking_signature"] if "thinking_signature" in keys else None
            ),
            tool_name=row["tool_name"],
            tool_args=json.loads(row["tool_args"]) if row["tool_args"] else None,
            turn_id=row["turn_id"] if "turn_id" in keys else None,
            tool_use_id=row["tool_use_id"] if "tool_use_id" in keys else None,
            created_at=datetime.fromisoformat(row["created_at"]),
        )
