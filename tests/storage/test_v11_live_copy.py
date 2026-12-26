"""Upgrade a copy of a real database: ``COACH_DB_COPY=<copy> pytest -m integration``.

The test copies the given file again, so it never changes it.
"""

import os
import shutil
import sqlite3

import pytest

from dsa_coach.services.attempts import session_attempt
from dsa_coach.services.dashboard_service import get_dashboard_summary
from dsa_coach.services.practice import current
from dsa_coach.storage.db import Database

COPY = os.environ.get("COACH_DB_COPY", "")
pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(not COPY, reason="COACH_DB_COPY is not set"),
]


def rows(path) -> dict[str, tuple[list[str], list[tuple]]]:
    """Return the columns and rows of every table."""
    with sqlite3.connect(f"file:{path}?mode=ro", uri=True) as conn:
        names = [
            n
            for (n,) in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
                " AND name NOT LIKE 'sqlite_%' AND name != 'schema_version'"
            )
        ]
        out = {}
        for name in names:
            cursor = conn.execute(f'SELECT rowid, * FROM "{name}" ORDER BY rowid')
            out[name] = ([c[0] for c in cursor.description], cursor.fetchall())
        return out


async def test_upgrade_keeps_every_row(tmp_path):
    path = tmp_path / "coach.db"
    shutil.copy2(COPY, path)
    before = rows(path)
    async with Database(path) as db:
        summary = await get_dashboard_summary(db)
    after = rows(path)
    for table, (columns, old) in before.items():
        new_columns, new = after[table]
        keep = [new_columns.index(c) for c in columns]
        assert [tuple(r[i] for i in keep) for r in new] == old, table
    assert after["attempts"][1] == []
    columns, completions = before["quest_completions"]
    solved = sum(1 for r in completions if r[columns.index("success")])
    assert summary["stats"]["total_solved"] == solved > 0
    open_queues = 0
    async with Database(path) as db:
        for row in before["sessions"][1]:
            session = await db.get_session(row[before["sessions"][0].index("id")])
            item = current(session)
            if item and item["status"] == "pending":
                attempt = await session_attempt(db, session)
                assert attempt is not None and attempt.quest_id == item["quest_id"]
                open_queues += 1
    print(f"{solved} solved, {open_queues} open review questions load")
    with sqlite3.connect(path) as conn:
        assert conn.execute("PRAGMA integrity_check").fetchone() == ("ok",)
