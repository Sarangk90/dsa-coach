"""Tests for interview_date persistence on user_profiles."""

import tempfile
from pathlib import Path

import pytest
import pytest_asyncio

from dsa_coach.storage.db import Database


@pytest_asyncio.fixture
async def test_db():
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        db_path = Path(f.name)
    db = Database(db_path)
    await db.connect()
    yield db
    await db.close()
    db_path.unlink(missing_ok=True)


@pytest.mark.asyncio
async def test_interview_date_defaults_none(test_db):
    profile = await test_db.get_or_create_profile("u1")
    assert profile.interview_date is None
    assert await test_db.get_interview_date("u1") is None


@pytest.mark.asyncio
async def test_set_and_get_interview_date(test_db):
    await test_db.set_interview_date("u1", "2026-06-14")
    assert await test_db.get_interview_date("u1") == "2026-06-14"
    profile = await test_db.get_or_create_profile("u1")
    assert profile.interview_date == "2026-06-14"


@pytest.mark.asyncio
async def test_set_interview_date_preserves_other_fields(test_db):
    await test_db.get_or_create_profile("u1")
    await test_db.conn.execute(
        "UPDATE user_profiles SET name = 'Sarang', quests_completed = 5 WHERE id = 'u1'"
    )
    await test_db.conn.commit()

    await test_db.set_interview_date("u1", "2026-06-14")

    p2 = await test_db.get_or_create_profile("u1")
    assert p2.name == "Sarang"
    assert p2.quests_completed == 5
    assert p2.interview_date == "2026-06-14"
