"""Tests for the dashboard's progress-marking actions.

`mark_solved` / `mark_reviewed` are the seam the Streamlit UI calls into -
thin wrappers around `SyncDatabase.record_solve` / `record_review_result`
(themselves wrappers around the shared `progress_recorder` service). These
tests exercise them end-to-end against a temp database via the `db_path`
override, so no test ever touches the real `coach.db`.
"""

from dsa_coach.web.actions import mark_reviewed, mark_solved


def test_mark_solved_writes_a_new_completion(tmp_path):
    db_path = tmp_path / "actions.db"

    outcome = mark_solved(
        "arrays_hashing_two_sum", time_minutes=20, hints_used=0, db_path=db_path
    )

    assert outcome is not None
    assert outcome.already_completed is False
    assert outcome.pattern_id == "arrays_hashing"

    from dsa_coach.storage.sync import SyncDatabase

    with SyncDatabase(db_path) as db:
        completion = db.get_quest_completion("default", "arrays_hashing_two_sum")
        assert completion is not None
        assert completion.time_minutes == 20


def test_mark_solved_twice_reports_already_completed(tmp_path):
    db_path = tmp_path / "actions.db"

    mark_solved("arrays_hashing_two_sum", db_path=db_path)
    second = mark_solved("arrays_hashing_two_sum", db_path=db_path)

    assert second is not None
    assert second.already_completed is True


def test_mark_solved_unknown_quest_returns_none(tmp_path):
    db_path = tmp_path / "actions.db"

    assert mark_solved("not_a_real_quest_id", db_path=db_path) is None


def test_mark_reviewed_requires_a_prior_solve(tmp_path):
    db_path = tmp_path / "actions.db"

    # Nothing solved yet - there's no completion record to review.
    assert mark_reviewed("arrays_hashing_two_sum", db_path=db_path) is None

    mark_solved("arrays_hashing_two_sum", db_path=db_path)
    outcome = mark_reviewed("arrays_hashing_two_sum", success=True, db_path=db_path)

    assert outcome is not None
    assert outcome.review_count == 1
    assert outcome.next_review_in_days > 0


def test_mark_reviewed_failed_review_still_schedules_a_retry(tmp_path):
    db_path = tmp_path / "actions.db"

    mark_solved("arrays_hashing_two_sum", db_path=db_path)
    outcome = mark_reviewed("arrays_hashing_two_sum", success=False, db_path=db_path)

    assert outcome is not None
    assert outcome.next_review_in_days >= 1


def test_actions_use_isolated_users(tmp_path):
    """A custom user_id keeps dashboard actions scoped, e.g. for future
    multi-user support, without touching the "default" profile's data."""
    db_path = tmp_path / "actions.db"

    mark_solved("arrays_hashing_two_sum", user_id="alt_user", db_path=db_path)

    from dsa_coach.storage.sync import SyncDatabase

    with SyncDatabase(db_path) as db:
        assert db.get_quest_completion("default", "arrays_hashing_two_sum") is None
        assert db.get_quest_completion("alt_user", "arrays_hashing_two_sum") is not None
