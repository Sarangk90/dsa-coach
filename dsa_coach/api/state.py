"""Shared application state for the FastAPI server."""

from __future__ import annotations

import asyncio
from collections import OrderedDict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from dsa_coach.storage.db import Database


@dataclass
class AppState:
    """Lifespan-owned server resources: DB, CSRF token, per-session locks, idempotency cache."""

    db: Database
    csrf_token: str
    solutions_dir: Path
    user_id: str = "default"
    _session_locks: dict[str, asyncio.Lock] = field(default_factory=dict)
    _idempotency_cache: OrderedDict[str, dict[str, Any]] = field(
        default_factory=OrderedDict
    )
    _max_idempotency_entries: int = 256

    def session_lock(self, session_id: str) -> asyncio.Lock:
        """Return the asyncio.Lock serializing turns for ``session_id``."""
        lock = self._session_locks.get(session_id)
        if lock is None:
            lock = asyncio.Lock()
            self._session_locks[session_id] = lock
        return lock

    def get_idempotent(self, scope: str, key: str | None) -> dict[str, Any] | None:
        """Look up a previously cached response for ``(scope, key)``."""
        if not key:
            return None
        return self._idempotency_cache.get(f"{scope}:{key}")

    def store_idempotent(
        self, scope: str, key: str | None, payload: dict[str, Any]
    ) -> None:
        """Store an idempotent response with bounded LRU eviction."""
        if not key:
            return
        cache_key = f"{scope}:{key}"
        self._idempotency_cache[cache_key] = payload
        self._idempotency_cache.move_to_end(cache_key)
        while len(self._idempotency_cache) > self._max_idempotency_entries:
            self._idempotency_cache.popitem(last=False)
