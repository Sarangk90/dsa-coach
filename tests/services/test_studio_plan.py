from datetime import date, datetime, timedelta

import pytest

from dsa_coach.curriculum import load_all_problems
from dsa_coach.services.dashboard_service import (
    get_dashboard_summary,
    get_upcoming_schedule,
)
from dsa_coach.services.progress_recorder import retention_target
from dsa_coach.storage.db import Database
from dsa_coach.storage.models import QuestCompletion


@pytest.mark.parametrize("days", [-1, 0, 1, 6, 9, 10, 14, 15, 180])
def test_retention(days):
    today = date.today()
    assert retention_target(today, today + timedelta(days=days)) == (
        0.9 if 1 <= days <= 14 else 0.85
    )
    assert retention_target(today, None) == 0.85


@pytest.mark.asyncio
async def test_smart_plan_and_bounded_overflow(tmp_path):
    async with Database(tmp_path / "data.db") as db:
        old = datetime.now() - timedelta(days=1)
        for i, p in enumerate(load_all_problems("fast_track")[:42]):
            q = p["problem_id"]
            await db.upsert_quest_completion(
                QuestCompletion(
                    id=q,
                    quest_id=q,
                    pattern_id=p["pattern_id"],
                    completed_at=old,
                    last_reviewed=old,
                    next_review_in=8 if i == 1 else 1,
                )
            )
            await db.add_practice_event(
                "default", q, p["pattern_id"], "solve", event_date=old
            )
            if i == 0:
                await db.add_practice_event("default", q, p["pattern_id"], "review")
        before = db.conn.total_changes
        summary = await get_dashboard_summary(db)
        schedule = await get_upcoming_schedule(db)
        assert before == db.conn.total_changes
        items = summary["smart_review_plan"]["items"]
        assert items == summary["review_batch"]["today"] == schedule["days"][0]["items"]
        assert len(items) == 3
        assert all(len(day["items"]) <= 3 for day in schedule["days"])
        assert schedule["unplaced_overflow_count"] == 19
