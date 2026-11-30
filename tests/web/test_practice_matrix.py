"""Tests for the Practice Matrix aggregator."""

from datetime import date, datetime, timedelta

from dsa_coach.storage.models import ConceptUnderstanding, QuestCompletion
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


def test_matrix_exposes_cell_events_with_hints_and_time(tmp_path):
    """cell_events keeps the full per-day event facts behind each `cells` marker
    (hints/time were previously read from practice_events and then discarded)."""
    db_path = tmp_path / "cell_events.db"
    with SyncDatabase(db_path) as db:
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
            hints_used=2,
            time_minutes=18,
            event_date=now,
        )
        matrix = get_practice_matrix(db, window_days=7, user_id="default")

    all_rows = [p for pat in matrix["patterns"] for p in pat["problems"]]
    two_sum = next(r for r in all_rows if r["name"].lower().startswith("two sum"))
    today_key = date.today().isoformat()
    # Existing marker shape is untouched...
    assert two_sum["cells"][today_key] == "first"
    # ...and the new field carries the full detail for the same day.
    assert two_sum["cell_events"][today_key] == {
        "event_type": "solve",
        "success": True,
        "time_minutes": 18,
        "hints_used": 2,
    }


def test_matrix_attaches_mistakes_to_matching_quest_id_only(tmp_path):
    """A mistake logged against one quest_id shows up on that problem's row and on
    its pattern's pattern-wide list, but not on a sibling problem or another pattern."""
    db_path = tmp_path / "mistakes.db"
    with SyncDatabase(db_path) as db:
        db.add_mistake(
            user_id="default",
            quest_id="arrays_hashing_two_sum",
            pattern_id="arrays_hashing",
            mistake_type="off_by_one",
            description="desc",
            lesson_learned="lesson",
        )
        matrix = get_practice_matrix(db, window_days=7, source="fast_track")

    all_rows = [p for pat in matrix["patterns"] for p in pat["problems"]]
    two_sum = next(r for r in all_rows if r["name"].lower().startswith("two sum"))
    assert two_sum["mistakes"] == [
        {
            "mistake_type": "off_by_one",
            "description": "desc",
            "lesson_learned": "lesson",
            "recurrence_count": 1,
        }
    ]
    sibling = next(
        r for r in all_rows if r["name"].lower().startswith("group anagrams")
    )
    assert sibling["mistakes"] == []

    arrays = next(p for p in matrix["patterns"] if p["pattern"] == "arrays_hashing")
    assert arrays["mistakes"] == two_sum["mistakes"]
    two_pointers = next(p for p in matrix["patterns"] if p["pattern"] == "two_pointers")
    assert two_pointers["mistakes"] == []


def test_matrix_loads_mistakes_in_a_single_bulk_query(tmp_path, monkeypatch):
    """Regression guard against N+1 mistake queries: SyncDatabase uses a single
    bulk get_all_mistakes() call rather than querying per-problem or per-pattern."""
    db_path = tmp_path / "callcount.db"
    with SyncDatabase(db_path) as db:
        bulk_calls: list[str] = []
        pattern_calls: list[str] = []
        original_bulk = SyncDatabase.get_all_mistakes
        original_pattern = SyncDatabase.get_pattern_mistakes

        def counting_bulk(self, user_id="default"):
            bulk_calls.append(user_id)
            return original_bulk(self, user_id)

        def counting_pattern(self, user_id, pattern_id):
            pattern_calls.append(pattern_id)
            return original_pattern(self, user_id, pattern_id)

        monkeypatch.setattr(SyncDatabase, "get_all_mistakes", counting_bulk)
        monkeypatch.setattr(SyncDatabase, "get_pattern_mistakes", counting_pattern)

        matrix = get_practice_matrix(db, window_days=7, source="fast_track")

    assert matrix["patterns"]
    assert len(bulk_calls) == 1
    assert pattern_calls == []


def test_matrix_pattern_concept_notes_capped_and_sorted_recent_first(tmp_path):
    """Concept notes are capped at 6 and ordered most-recently-taught first — some
    patterns accumulate many near-duplicate concept names (design doc §2/§5)."""
    db_path = tmp_path / "concepts.db"
    with SyncDatabase(db_path) as db:
        base = datetime(2026, 1, 1)
        for i in range(8):
            db.upsert_concept_understanding(
                ConceptUnderstanding(
                    id=f"default_arrays_hashing_concept_{i}",
                    user_id="default",
                    pattern_id="arrays_hashing",
                    concept=f"concept_{i}",
                    understood=True,
                    taught_at=base + timedelta(days=i),
                    notes=f"note {i}",
                )
            )
        matrix = get_practice_matrix(db, window_days=7, source="fast_track")

    arrays = next(p for p in matrix["patterns"] if p["pattern"] == "arrays_hashing")
    assert arrays["concept_notes_total"] == 8
    assert len(arrays["concept_notes"]) == 6
    assert arrays["concept_notes"][0]["concept"] == "concept_7"  # most recent first
    assert arrays["concept_notes"][-1]["concept"] == "concept_2"  # 6 shown: 7..2


def test_matrix_pattern_struggling_concepts_grouped_and_fetched_once(
    tmp_path, monkeypatch
):
    """get_struggling_concepts is called exactly once for the whole matrix build (it
    already returns every pattern's data in one query), and results are grouped by
    pattern_id so they land on the right pattern only."""
    db_path = tmp_path / "struggling.db"
    with SyncDatabase(db_path) as db:
        db.upsert_concept_understanding(
            ConceptUnderstanding(
                id="default_trees_concept_x",
                user_id="default",
                pattern_id="trees",
                concept="concept_x",
                understood=False,
            )
        )
        calls: list[str] = []
        original = SyncDatabase.get_struggling_concepts

        def counting(self, user_id):
            calls.append(user_id)
            return original(self, user_id)

        monkeypatch.setattr(SyncDatabase, "get_struggling_concepts", counting)

        matrix = get_practice_matrix(db, window_days=7, source="fast_track")

    assert calls == ["default"]
    trees = next(p for p in matrix["patterns"] if p["pattern"] == "trees")
    assert any(c["concept"] == "concept_x" for c in trees["struggling_concepts"])
    arrays = next(p for p in matrix["patterns"] if p["pattern"] == "arrays_hashing")
    assert arrays["struggling_concepts"] == []
