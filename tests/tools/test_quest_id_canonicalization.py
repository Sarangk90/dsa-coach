"""Tests for canonical quest ID handling during start/complete flows."""

from datetime import datetime
from pathlib import Path

import pytest
import pytest_asyncio

from dsa_coach.storage.db import Database
from dsa_coach.storage.models import QuestCompletion
from dsa_coach.tools.consolidated import (
    complete_quest,
    manage_solution,
    record_review,
    review_code,
    start_quest,
)
from dsa_coach.tools.quest_helpers import _resolve_canonical_quest_id
from tests.attempt_helpers import prove


@pytest_asyncio.fixture
async def test_db(tmp_path: Path):
    """Create a fresh test database."""
    db = Database(tmp_path / "test.db")
    await db.connect()
    yield db
    await db.close()


def test_resolve_canonical_quest_id_from_alias():
    """Fuzzy aliases should resolve to curriculum problem_id values."""
    assert _resolve_canonical_quest_id("course_schedule") == "graphs_course_schedule"
    assert (
        _resolve_canonical_quest_id("course_schedule_ii") == "graphs_course_schedule_ii"
    )


def test_resolve_canonical_quest_id_passthrough():
    """Canonical IDs should remain unchanged."""
    assert (
        _resolve_canonical_quest_id("graphs_course_schedule")
        == "graphs_course_schedule"
    )


@pytest.mark.asyncio
async def test_start_quest_canonicalizes_alias_id(test_db: Database):
    """Starting with an alias stores the canonical quest ID in the session."""
    user_id = "test_user"

    result = await start_quest(
        db=test_db,
        quest_id="course_schedule",
        open_browser=False,
        user_id=user_id,
    )
    assert result.success

    session = await test_db.get_latest_session(user_id)
    assert session is not None
    assert session.current_quest == "graphs_course_schedule"


@pytest.mark.asyncio
async def test_complete_quest_records_canonical_id_from_alias_start(test_db: Database):
    """Completing after an alias start should persist the canonical quest ID."""
    user_id = "test_user"

    await start_quest(
        db=test_db,
        quest_id="course_schedule",
        open_browser=False,
        user_id=user_id,
    )

    complete_result = await complete_quest(
        db=test_db,
        success=True,
        time_minutes=30,
        user_id=user_id,
    )
    assert complete_result.success
    assert complete_result.data["quest_id"] == "graphs_course_schedule"

    completion = await test_db.get_quest_completion(user_id, "graphs_course_schedule")
    assert completion is not None
    assert await test_db.get_quest_completion(user_id, "course_schedule") is None


@pytest.mark.asyncio
async def test_manage_solution_create_uses_canonical_filename(
    test_db: Database, mock_workspace: Path
):
    """Creating a solution from an alias writes the canonical filename."""
    result = await manage_solution(
        db=test_db,
        action="create",
        quest_id="course_schedule",
    )
    assert result.success

    canonical = mock_workspace / "solutions" / "graphs" / "graphs_course_schedule.py"
    alias = mock_workspace / "solutions" / "graphs" / "course_schedule.py"
    assert canonical.exists()
    assert not alias.exists()


@pytest.mark.asyncio
async def test_review_code_returns_canonical_id(test_db: Database):
    """review_code echoes the canonical quest id, not the alias."""
    result = await review_code(
        db=test_db,
        code="def can_finish(): return True",
        quest_id="course_schedule",
    )
    assert result.success
    assert result.data["quest_id"] == "graphs_course_schedule"


@pytest.mark.asyncio
async def test_record_review_resolves_alias_to_existing_completion(test_db: Database):
    """Recording a review via an alias finds the canonical completion."""
    user_id = "default"
    await test_db.upsert_quest_completion(
        QuestCompletion(
            id=f"{user_id}_graphs_course_schedule",
            user_id=user_id,
            quest_id="graphs_course_schedule",
            pattern_id="graphs",
            completed_at=datetime.now(),
        )
    )

    await prove(test_db, "graphs_course_schedule", user_id=user_id)
    result = await record_review(
        db=test_db,
        quest_id="course_schedule",
        success=True,
        user_id=user_id,
    )
    assert result.success

    completion = await test_db.get_quest_completion(user_id, "graphs_course_schedule")
    assert completion is not None
    assert completion.review_count == 1
