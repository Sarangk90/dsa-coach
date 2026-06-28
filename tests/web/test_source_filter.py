"""Tests for the dashboard curriculum-source viewing lens.

The dashboard loads the union of fast_track + neetcode_150, but a global
source filter lets the user view one curriculum at a time (default: Fast Track)
so the extra NeetCode problems don't overwhelm the fast_track-first workflow.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

from dsa_coach.storage.models import QuestCompletion
from dsa_coach.storage.sync import SyncDatabase
from dsa_coach.web.data import (
    CURRICULUM_SOURCE_MODES,
    calculate_streak,
    get_all_problems_with_status,
    get_due_reviews_data,
    get_pattern_progress_data,
    get_practice_matrix,
    get_review_queue,
    get_velocity_metrics,
    load_all_problems,
)

# A pattern that exists ONLY in neetcode_150 (never in fast_track).
NEETCODE_ONLY_PATTERN = "greedy"
# A real problem in each curriculum (see tests/tools/test_curriculum_modes.py).
FAST_TRACK_QUEST = "arrays_hashing_two_sum"
FAST_TRACK_PATTERN = "arrays_hashing"
NEETCODE_ONLY_QUEST = "greedy_gas_station"


def _add_completion(
    db: SyncDatabase,
    quest_id: str,
    pattern_id: str,
    completed_at: datetime,
    *,
    next_review_in: int = 1,
) -> None:
    db.upsert_quest_completion(
        QuestCompletion(
            id=f"default_{quest_id}",
            user_id="default",
            quest_id=quest_id,
            pattern_id=pattern_id,
            completed_at=completed_at,
            last_reviewed=completed_at,
            next_review_in=next_review_in,
            success=True,
        )
    )


def test_source_modes_mapping_has_expected_labels():
    assert CURRICULUM_SOURCE_MODES["Fast Track"] == "fast_track"
    assert CURRICULUM_SOURCE_MODES["NeetCode 150"] == "neetcode_150"
    assert CURRICULUM_SOURCE_MODES["All"] is None


def test_load_all_problems_union_includes_both_sources():
    problems = load_all_problems()
    sources = {p["source"] for p in problems}
    assert sources == {"fast_track", "neetcode_150"}


def test_load_all_problems_fast_track_only():
    problems = load_all_problems("fast_track")
    assert problems
    assert all(p["source"] == "fast_track" for p in problems)
    assert NEETCODE_ONLY_PATTERN not in {p["pattern_id"] for p in problems}


def test_load_all_problems_neetcode_only():
    problems = load_all_problems("neetcode_150")
    assert problems
    assert all(p["source"] == "neetcode_150" for p in problems)
    assert NEETCODE_ONLY_PATTERN in {p["pattern_id"] for p in problems}


def test_every_problem_has_a_clickable_leetcode_url():
    """All rows (incl. NeetCode, which only stores ``url``) expose a valid link."""
    for p in load_all_problems():
        url = p["leetcode_url"]
        assert url.startswith("https://leetcode.com/problems/"), (
            f"{p['problem_id']} has no usable LeetCode URL: {url!r}"
        )


def test_fast_track_is_a_strict_subset_of_union():
    union = len(load_all_problems())
    ft = len(load_all_problems("fast_track"))
    nc = len(load_all_problems("neetcode_150"))
    assert ft < union
    assert ft + nc == union


def test_get_all_problems_with_status_respects_source(tmp_path: Path):
    db_path = tmp_path / "src.db"
    with SyncDatabase(db_path) as db:
        ft = get_all_problems_with_status(db, source="fast_track")
        nc = get_all_problems_with_status(db, source="neetcode_150")
        union = get_all_problems_with_status(db)

    assert all(p["source"] == "fast_track" for p in ft)
    assert all(p["source"] == "neetcode_150" for p in nc)
    assert len(ft) + len(nc) == len(union)


def test_pattern_progress_excludes_neetcode_only_patterns_under_fast_track(
    tmp_path: Path,
):
    db_path = tmp_path / "patsrc.db"
    with SyncDatabase(db_path) as db:
        ft_patterns = {
            p["pattern_id"] for p in get_pattern_progress_data(db, source="fast_track")
        }
        all_patterns = {p["pattern_id"] for p in get_pattern_progress_data(db)}

    assert NEETCODE_ONLY_PATTERN not in ft_patterns
    assert NEETCODE_ONLY_PATTERN in all_patterns


def test_velocity_metrics_respect_source(tmp_path: Path):
    """Activity/pace count only the completions visible under the lens."""
    now = datetime.now()
    with SyncDatabase(tmp_path / "vel.db") as db:
        _add_completion(db, FAST_TRACK_QUEST, FAST_TRACK_PATTERN, now)
        _add_completion(db, NEETCODE_ONLY_QUEST, NEETCODE_ONLY_PATTERN, now)

        ft_total = sum(
            get_velocity_metrics(db, source="fast_track")["by_date"].values()
        )
        nc_total = sum(
            get_velocity_metrics(db, source="neetcode_150")["by_date"].values()
        )
        all_total = sum(get_velocity_metrics(db)["by_date"].values())

    assert ft_total == 1
    assert nc_total == 1
    assert all_total == 2


def test_streak_respects_source(tmp_path: Path):
    """A fast_track-only streak isn't inflated by a one-off NeetCode solve."""
    today = datetime.now()
    yesterday = today - timedelta(days=1)
    with SyncDatabase(tmp_path / "streak.db") as db:
        # Two consecutive fast_track days -> streak of 2 under the fast_track lens.
        _add_completion(db, FAST_TRACK_QUEST, FAST_TRACK_PATTERN, today)
        _add_completion(
            db, "arrays_hashing_group_anagrams", FAST_TRACK_PATTERN, yesterday
        )
        # A single NeetCode solve today -> streak of 1 under the NeetCode lens.
        _add_completion(db, NEETCODE_ONLY_QUEST, NEETCODE_ONLY_PATTERN, today)

        assert calculate_streak(db, source="fast_track") == 2
        assert calculate_streak(db, source="neetcode_150") == 1
        assert calculate_streak(db) == 2


def test_review_queue_respects_source(tmp_path: Path):
    """Overdue reviews are scoped to the active lens."""
    long_ago = datetime.now() - timedelta(days=30)
    with SyncDatabase(tmp_path / "rev.db") as db:
        _add_completion(db, FAST_TRACK_QUEST, FAST_TRACK_PATTERN, long_ago)
        _add_completion(db, NEETCODE_ONLY_QUEST, NEETCODE_ONLY_PATTERN, long_ago)

        ft_ids = {
            r["quest_id"] for r in get_review_queue(db, source="fast_track")["overdue"]
        }
        nc_ids = {
            r["quest_id"]
            for r in get_review_queue(db, source="neetcode_150")["overdue"]
        }
        all_ids = {r["quest_id"] for r in get_review_queue(db)["overdue"]}

    assert ft_ids == {FAST_TRACK_QUEST}
    assert nc_ids == {NEETCODE_ONLY_QUEST}
    assert all_ids == {FAST_TRACK_QUEST, NEETCODE_ONLY_QUEST}


def test_due_reviews_data_respects_source(tmp_path: Path):
    """The due-reviews list is scoped to the active lens."""
    long_ago = datetime.now() - timedelta(days=30)
    with SyncDatabase(tmp_path / "due.db") as db:
        _add_completion(db, FAST_TRACK_QUEST, FAST_TRACK_PATTERN, long_ago)
        _add_completion(db, NEETCODE_ONLY_QUEST, NEETCODE_ONLY_PATTERN, long_ago)

        ft_ids = {r["quest_id"] for r in get_due_reviews_data(db, source="fast_track")}
        all_ids = {r["quest_id"] for r in get_due_reviews_data(db)}

    assert NEETCODE_ONLY_QUEST not in ft_ids
    assert FAST_TRACK_QUEST in ft_ids
    assert {FAST_TRACK_QUEST, NEETCODE_ONLY_QUEST} <= all_ids


def test_practice_matrix_respects_source(tmp_path: Path):
    db_path = tmp_path / "matsrc.db"
    with SyncDatabase(db_path) as db:
        ft_patterns = {
            pat["pattern"]
            for pat in get_practice_matrix(db, source="fast_track")["patterns"]
        }
        all_patterns = {pat["pattern"] for pat in get_practice_matrix(db)["patterns"]}

    assert NEETCODE_ONLY_PATTERN not in ft_patterns
    assert NEETCODE_ONLY_PATTERN in all_patterns
