"""User profile database operations mixin."""

from __future__ import annotations

import contextlib
from collections.abc import AsyncIterator
from datetime import datetime

import aiosqlite

from .models import UserProfile


class ProfileMixin:
    """Mixin providing user profile CRUD operations."""

    @property
    def conn(self) -> aiosqlite.Connection:
        raise NotImplementedError

    async def _commit_if_needed(self) -> None:
        await self.conn.commit()

    @contextlib.asynccontextmanager
    async def _write_guard(self) -> AsyncIterator[None]:
        yield

    async def get_profile_or_default(self, user_id: str = "default") -> UserProfile:
        return await self._profile(user_id, create=False)

    async def get_or_create_profile(self, user_id: str = "default") -> UserProfile:
        return await self._profile(user_id, create=True)

    async def _profile(self, user_id: str, *, create: bool) -> UserProfile:
        """Get user profile, creating if it doesn't exist."""
        async with self.conn.execute(
            "SELECT * FROM user_profiles WHERE id = ?", (user_id,)
        ) as cursor:
            row = await cursor.fetchone()
            if row:
                # interview_date may be absent on legacy schemas (e.g. right after
                # the gamification migration recreates the table) until the next
                # connect re-adds it; read it defensively via dict conversion.
                row_data = dict(row)
                return UserProfile(
                    id=row_data["id"],
                    name=row_data["name"],
                    quests_completed=row_data["quests_completed"],
                    created_at=datetime.fromisoformat(row_data["created_at"]),
                    last_active=datetime.fromisoformat(row_data["last_active"]),
                    interview_date=row_data.get("interview_date"),
                    warmup_closed_date=row_data.get("warmup_closed_date"),
                )

        if not create:
            return UserProfile(id=user_id)
        # Create new profile (INSERT OR IGNORE prevents concurrent first-boot race)
        now = datetime.now()
        profile = UserProfile(id=user_id, created_at=now, last_active=now)
        async with self._write_guard():
            await self.conn.execute(
                """
                INSERT OR IGNORE INTO user_profiles (id, name, quests_completed, created_at, last_active)
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    profile.id,
                    profile.name,
                    profile.quests_completed,
                    profile.created_at.isoformat(),
                    profile.last_active.isoformat(),
                ),
            )
            await self._commit_if_needed()
        return profile

    async def update_profile(self, profile: UserProfile) -> None:
        """Update user profile."""
        profile.last_active = datetime.now()
        async with self._write_guard():
            await self.conn.execute(
                """
                UPDATE user_profiles SET
                    name = ?, quests_completed = ?, last_active = ?
                WHERE id = ?
                """,
                (
                    profile.name,
                    profile.quests_completed,
                    profile.last_active.isoformat(),
                    profile.id,
                ),
            )
            await self._commit_if_needed()

    async def get_interview_date(self, user_id: str = "default") -> str | None:
        """Return the stored interview date (ISO string) or None."""
        async with self.conn.execute(
            "SELECT interview_date FROM user_profiles WHERE id = ?", (user_id,)
        ) as cursor:
            row = await cursor.fetchone()
            return row["interview_date"] if row else None

    async def set_interview_date(
        self, user_id: str, interview_date: str | None
    ) -> None:
        """Set/clear the interview date without touching other profile fields."""
        await self.get_or_create_profile(user_id)
        async with self._write_guard():
            await self.conn.execute(
                "UPDATE user_profiles SET interview_date = ? WHERE id = ?",
                (interview_date, user_id),
            )
            await self._commit_if_needed()
