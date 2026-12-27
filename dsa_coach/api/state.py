"""Shared application state for the FastAPI server."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from pathlib import Path

from dsa_coach.storage.db import Database


@dataclass
class AppState:
    """Lifespan-owned server resources: DB, CSRF token, per-session locks, idempotency cache."""

    db: Database
    csrf_token: str
    solutions_dir: Path
    user_id: str = "default"
    _session_locks: dict[str, asyncio.Lock] = field(default_factory=dict)

    def session_lock(self, session_id: str) -> asyncio.Lock:
        """Return the asyncio.Lock serializing turns for ``session_id``."""
        lock = self._session_locks.get(session_id)
        if lock is None:
            lock = asyncio.Lock()
            self._session_locks[session_id] = lock
        return lock
