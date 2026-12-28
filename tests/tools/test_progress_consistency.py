"""Tests that pattern progress stays consistent with the live curriculum."""

from datetime import datetime
from pathlib import Path

import pytest
import pytest_asyncio

from dsa_coach.curriculum import load_all_problems
from dsa_coach.services.dashboard_service import get_pattern_standings
from dsa_coach.storage.db import Database
from dsa_coach.storage.models import QuestCompletion
from dsa_coach.tools.pattern_learning import get_pattern_details

GRAPH_QUESTS = [
    "graphs_number_of_islands",
    "graphs_clone_graph",
    "graphs_rotting_oranges",
    "graphs_01_matrix",
    "graphs_course_schedule",
    "graphs_course_schedule_ii",
]


@pytest_asyncio.fixture
async def test_db(tmp_path: Path):
    db = Database(tmp_path / "test.db")
    await db.connect()
    yield db
    await db.close()


@pytest.mark.asyncio
async def test_get_pattern_details_progress_uses_curriculum_total(test_db: Database):
    """get_pattern_details computes progress against the live curriculum total."""
    user_id = "default"
    for qid in GRAPH_QUESTS:
        await test_db.upsert_quest_completion(
            QuestCompletion(
                id=f"{user_id}_{qid}",
                user_id=user_id,
                quest_id=qid,
                pattern_id="graphs",
                completed_at=datetime.now(),
            )
        )
    details = await get_pattern_details(
        db=test_db, pattern_id="graphs", user_id=user_id
    )
    assert details.success

    total = sum(p["pattern_id"] == "graphs" for p in load_all_problems("fast_track"))
    standing = (await get_pattern_standings(test_db, user_id))["graphs"]
    assert standing.total == total
    assert details.data["all_quests_count"] == total
    assert details.data["progress"]["quests_completed"] == len(GRAPH_QUESTS)
    assert details.data["progress"]["progress"] == standing.score
