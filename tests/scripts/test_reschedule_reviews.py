"""The reschedule script should pull completions into the run-up, curriculum order."""

from datetime import date, datetime, timedelta
from pathlib import Path

import pytest

from dsa_coach.storage.models import QuestCompletion
from dsa_coach.storage.sync import SyncDatabase
from scripts.reschedule_reviews import apply_plan, build_plan, order_completions


@pytest.fixture
def seeded_db(tmp_path: Path):
    with SyncDatabase(tmp_path / "coach.db") as db:
        for pid, qid, far in [
            ("graphs", "graphs_course_schedule", 30),
            ("arrays_hashing", "arrays_hashing_two_sum", 14),
            ("two_pointers", "two_pointers_3sum", 30),
        ]:
            db.upsert_quest_completion(
                QuestCompletion(
                    id=f"default_{qid}",
                    user_id="default",
                    quest_id=qid,
                    pattern_id=pid,
                    completed_at=datetime.now() - timedelta(days=5),
                    review_count=4,
                    last_reviewed=datetime.now(),
                    next_review_in=far,
                )
            )
        yield db


def test_order_completions_follows_curriculum(seeded_db: SyncDatabase):
    ordered = order_completions(seeded_db.get_completed_quests())
    patterns = [c.pattern_id for c in ordered]
    assert patterns.index("arrays_hashing") < patterns.index("two_pointers")
    assert patterns.index("two_pointers") < patterns.index("graphs")


def test_apply_plan_sets_first_pass_dates_and_resets_count(seeded_db: SyncDatabase):
    today = date(2026, 6, 7)
    plan, comp_by_id = build_plan(seeded_db, today, n_days=6)
    apply_plan(seeded_db, plan, comp_by_id, today)

    for c in seeded_db.get_completed_quests():
        assert c.review_count == 0
        due = c.last_reviewed.date() + timedelta(days=c.next_review_in)
        assert today < due <= date(2026, 6, 20)
        assert c.next_review_in == (plan[c.quest_id] - today).days
