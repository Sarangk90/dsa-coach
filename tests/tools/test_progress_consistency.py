"""Tests that pattern progress stays consistent with the live curriculum.

These guard against the stale-cache class of bug where pattern_progress
counters drift from the curriculum totals / quest_completions source of truth.
"""

from datetime import datetime
from pathlib import Path

import pytest
import pytest_asyncio

from dsa_coach.services.dashboard_service import get_pattern_standings
from dsa_coach.storage.db import Database
from dsa_coach.storage.models import PatternProgress, QuestCompletion
from dsa_coach.tools.consolidated import (
    complete_quest,
    get_pattern_details,
    start_quest,
)
from dsa_coach.tools.quest_helpers import _count_total_quests_for_pattern
from tests.attempt_helpers import prove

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
async def test_complete_quest_refreshes_stale_quests_total(
    test_db: Database, mock_workspace: Path
):
    """A stale quests_total is refreshed from the curriculum on completion."""
    user_id = "default"
    await test_db.upsert_pattern_progress(
        PatternProgress(
            id=f"{user_id}_two_pointers",
            user_id=user_id,
            pattern_id="two_pointers",
            quests_total=4,  # stale: fast_track now has more
        )
    )

    await start_quest(
        db=test_db,
        quest_id="two_pointers_3sum",
        open_browser=False,
        user_id=user_id,
    )
    await prove(test_db, "two_pointers_3sum", user_id=user_id)
    await complete_quest(db=test_db, user_id=user_id)

    pp = await test_db.get_pattern_progress(user_id, "two_pointers")
    expected_total = _count_total_quests_for_pattern("two_pointers", "fast_track")
    assert pp.quests_total == expected_total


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
    # Stale cache claims a smaller denominator.
    await test_db.upsert_pattern_progress(
        PatternProgress(
            id=f"{user_id}_graphs",
            user_id=user_id,
            pattern_id="graphs",
            quests_total=8,
            quests_completed=6,
            progress=71,
        )
    )

    details = await get_pattern_details(
        db=test_db, pattern_id="graphs", user_id=user_id
    )
    assert details.success

    total = _count_total_quests_for_pattern("graphs", "fast_track")
    standing = (await get_pattern_standings(test_db, user_id))["graphs"]
    assert standing.total == total
    assert details.data["all_quests_count"] == total
    assert details.data["progress"]["quests_completed"] == len(GRAPH_QUESTS)
    assert details.data["progress"]["progress"] == standing.score
