"""Tests for the Practice Matrix aggregator."""

from datetime import date, datetime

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
    today_key = date.today().isoformat()
    assert "slice" in two_sum  # slice membership exposed for S1/S2/S3 clarity
    assert two_sum["cells"].get(today_key) == "first"
    # completed today, next review tomorrow -> not yet due -> "ok"
    assert two_sum["status"] == "ok"
    # next_review_date is populated for solved problems
    assert two_sum["next_review_date"] is not None


def test_matrix_reports_pattern_done_and_total(tmp_path):
    """Each pattern row exposes done/total so gaps are visible at a glance."""
    now = datetime.now()
    db_path = tmp_path / "counts.db"
    with SyncDatabase(db_path) as db:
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
        matrix = get_practice_matrix(db, window_days=7, source="fast_track")

    arrays = next(p for p in matrix["patterns"] if p["pattern"] == "arrays_hashing")
    assert arrays["total"] == 6  # fast_track arrays_hashing count
    assert arrays["done"] == 1
    # done never exceeds total for any pattern
    for pat in matrix["patterns"]:
        assert 0 <= pat["done"] <= pat["total"]


def test_matrix_marks_not_started_as_todo(tmp_path):
    db_path = tmp_path / "matrix2.db"
    with SyncDatabase(db_path) as db:
        matrix = get_practice_matrix(db, window_days=7, user_id="default")

    all_rows = [p for pat in matrix["patterns"] for p in pat["problems"]]
    # With no events/completions at all, every row is 'todo' with empty cells.
    assert all_rows, "expected curriculum problems as rows"
    assert all(r["status"] == "todo" and r["cells"] == {} for r in all_rows)


def test_matrix_exposes_leetcode_url(tmp_path):
    """Every matrix row (across the full union) exposes a valid LeetCode URL.

    NeetCode 150 problems store their link under ``url`` rather than
    ``leetcode_url``; the loader falls back to it so every row stays clickable.
    """
    db_path = tmp_path / "matrix3.db"
    with SyncDatabase(db_path) as db:
        matrix = get_practice_matrix(db, window_days=7, user_id="default")

    all_rows = [p for pat in matrix["patterns"] for p in pat["problems"]]
    assert all_rows, "expected curriculum problems as rows"
    for row in all_rows:
        assert "leetcode_url" in row, f"missing leetcode_url on row: {row.get('name')}"
        url = row["leetcode_url"]
        assert url.startswith("https://leetcode.com/problems/"), (
            f"unexpected URL for {row.get('name')!r}: {url!r}"
        )
