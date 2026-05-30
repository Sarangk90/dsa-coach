"""Tests for the Practice Matrix aggregator."""

from datetime import datetime

from dsa_coach.storage.models import QuestCompletion
from dsa_coach.storage.sync import SyncDatabase
from dsa_coach.web.data import get_practice_matrix


def test_matrix_includes_all_problems_and_marks_solve(tmp_path):
    db_path = tmp_path / "matrix.db"
    with SyncDatabase(db_path) as db:
        # A real solve writes BOTH a completion (drives status) and an event
        # (drives the day cell). Mirror that here.
        now = datetime.now()
        db.upsert_quest_completion(
            QuestCompletion(
                id="default_arrays_hashing_two_sum",
                user_id="default",
                quest_id="arrays_hashing_two_sum",
                pattern_id="arrays_hashing",
                completed_at=now,
                last_reviewed=now,
                next_review_in=1,
                success=True,
            )
        )
        db.add_practice_event(
            user_id="default",
            quest_id="arrays_hashing_two_sum",
            pattern_id="arrays_hashing",
            event_type="solve",
            success=True,
            event_date=now,
        )

        matrix = get_practice_matrix(db, window_days=7, user_id="default")

    # All curriculum problems appear as rows, grouped by pattern.
    all_rows = [p for pat in matrix["patterns"] for p in pat["problems"]]
    two_sum = next(r for r in all_rows if r["name"].lower().startswith("two sum"))
    today_key = matrix["days"][-1]
    assert "slice" in two_sum  # slice membership exposed for S1/S2/S3 clarity
    assert two_sum["cells"].get(today_key) == "first"
    # completed today, next review tomorrow -> not yet due -> "ok"
    assert two_sum["status"] == "ok"


def test_matrix_marks_not_started_as_todo(tmp_path):
    db_path = tmp_path / "matrix2.db"
    with SyncDatabase(db_path) as db:
        matrix = get_practice_matrix(db, window_days=7, user_id="default")

    all_rows = [p for pat in matrix["patterns"] for p in pat["problems"]]
    # With no events/completions at all, every row is 'todo' with empty cells.
    assert all_rows, "expected curriculum problems as rows"
    assert all(r["status"] == "todo" and r["cells"] == {} for r in all_rows)
