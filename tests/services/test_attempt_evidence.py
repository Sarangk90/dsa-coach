"""Evidence is saved when it happens, once, in the right attempt."""

import asyncio

import pytest

from dsa_coach.domain.credit import POINTS, code_digest
from dsa_coach.services.attempts import (
    open_practice,
    record_points,
    record_run,
    record_self_report,
    record_solution_shown,
    session_attempt,
)
from dsa_coach.services.practice import AttemptConflictError, slot
from dsa_coach.storage.db import Database
from tests.attempt_helpers import (
    DRAFT,
    OTHER_SOLUTION,
    SOLUTION,
    STARTER,
    TWO_SUM,
    Learner,
    day,
    solved_before,
)


@pytest.fixture
async def db(tmp_path):
    async with Database(tmp_path / "coach.db") as database:
        yield database


@pytest.fixture
def learner(db):
    return Learner(db)


async def practice(db, *, session="s", now=None, **kwargs):
    return await open_practice(
        db,
        "default",
        TWO_SUM,
        session_id=session,
        source="fast_track",
        now=now or day(1),
        **kwargs,
    )


async def queue_session(db, **item):
    session = await db.create_session(session_type="review", current_quest=TWO_SUM)
    question = {**slot(TWO_SUM, "Two Sum"), **item}
    saved = await db.update_session_metadata(
        session.id, {"review_queue": [question], "source": "fast_track"}
    )
    return saved, question


async def test_partial_work_survives_a_new_session(db):  # C4
    first = await practice(db, session="s1")
    await record_points(db, first.id, ["approach"], message_id="m1", said_at=day(1))
    await record_run(db, first.id, DRAFT, passed=False, started_at=day(1))
    again = await practice(db, session="s2", now=day(5))
    assert again.id == first.id
    assert list(again.explanation) == ["approach"] and again.draft_code == DRAFT


async def test_running_the_old_saved_solution_proves_nothing(db):  # C6
    await solved_before(db, TWO_SUM)
    a = await practice(db, saved_code=SOLUTION)
    a = await record_run(db, a.id, SOLUTION, passed=True, started_at=day(1, minute=5))
    assert a.passed_at is None and a.draft_code is None
    # The tab stays open until the next day.
    a = await record_run(db, a.id, SOLUTION, passed=True, started_at=day(2))
    assert a.passed_at is None


async def test_rewriting_after_blank_slate_counts(db):
    await solved_before(db, TWO_SUM)
    a = await practice(db, saved_code=SOLUTION)
    a = await practice(db, now=day(1, minute=2), blank=True)
    a = await record_run(db, a.id, SOLUTION, passed=True, started_at=day(1, minute=9))
    assert a.passed_independent is False  # they saw it today: Learning
    a = await practice(db, now=day(3), blank=True)
    a = await record_run(db, a.id, SOLUTION, passed=True, started_at=day(3, minute=9))
    assert a.passed_independent is True


@pytest.mark.parametrize("reopen", [False, True])
async def test_helped_code_run_again_the_next_day_proves_nothing(learner, reopen):
    await learner.show()
    await learner.run()
    learner.day(2)
    if reopen:
        await learner.open(saved_code=SOLUTION, saved_at=day(1, minute=2))
    await learner.run()
    assert learner.attempt.passed_independent is False
    learner.day(3)
    await learner.open(blank=True)
    await learner.run(code=OTHER_SOLUTION)  # an own rewrite on a later day
    assert learner.attempt.passed_independent is True


async def test_same_code_from_memory_counts_in_a_later_review(learner):
    await solved_before(learner.db, TWO_SUM)
    await learner.open(saved_code=SOLUTION)
    learner.day(8)
    await learner.review()
    await learner.run(code=SOLUTION)
    assert learner.attempt.passed_independent is True


async def test_saved_solution_is_recorded_once_per_day(db):
    await solved_before(db, TWO_SUM)
    for now in (day(1), day(1, minute=5), day(2)):
        a = await practice(db, now=now, saved_code=SOLUTION)
    assert [(s["kind"], s["digest"]) for s in a.solutions_shown] == [
        ("saved_solution", code_digest(SOLUTION))
    ] * 2


@pytest.mark.parametrize("solved, code", [(False, SOLUTION), (True, STARTER)])
async def test_an_unsolved_draft_or_a_starter_is_not_a_solution(db, solved, code):
    if solved:
        await solved_before(db, TWO_SUM)
    assert (await practice(db, saved_code=code)).solutions_shown == []


@pytest.mark.parametrize("seen", [False, True])
async def test_reopening_the_editor_on_own_new_code(db, seen):
    """A file written during the attempt is own work, unless a solution was shown."""
    await solved_before(db, TWO_SUM)  # solved earlier, but without a saved file
    a = await practice(db, saved_code=STARTER)
    if seen:
        await record_solution_shown(db, a.id, "algorithm", now=day(1, minute=1))
    a = await practice(db, now=day(2), saved_code=SOLUTION, saved_at=day(1, minute=30))
    a = await record_run(db, a.id, SOLUTION, passed=True, started_at=day(2, minute=5))
    assert bool(a.passed_independent) is not seen


async def test_own_code_from_today_is_not_a_shown_solution(learner):
    await learner.run()
    learner.attempt = learner.attempt.model_copy(
        update={"status": "finished", "finished_at": learner.now}
    )
    await learner.db.update_attempt(learner.attempt)
    await solved_before(learner.db, TWO_SUM, at=learner.now)
    saved = {"saved_code": SOLUTION, "saved_at": learner.now}
    assert (await learner.open(**saved)).solutions_shown == []
    learner.day(2)
    assert len((await learner.open(**saved)).solutions_shown) == 1


@pytest.mark.parametrize("helped_on", [1, 2])
async def test_own_code_written_today_after_help_still_counts(db, helped_on):
    """Closing and opening the editor never throws away the work of today."""
    await solved_before(db, TWO_SUM)  # solved earlier, but without a saved file
    a = await practice(db, saved_code=STARTER)
    await record_solution_shown(db, a.id, "algorithm", now=day(helped_on, minute=1))
    a = await practice(
        db, now=day(2, hour=11), saved_code=SOLUTION, saved_at=day(2, hour=10)
    )
    assert len(a.solutions_shown) == 1
    a = await record_run(db, a.id, SOLUTION, passed=True, started_at=day(2, hour=12))
    assert a.passed_at is not None
    assert a.passed_independent is (helped_on == 1)


@pytest.mark.parametrize("ran", [False, True])
async def test_a_small_edit_of_yesterdays_helped_code_is_not_proof(db, ran):
    a = await practice(db)
    await record_solution_shown(db, a.id, "code", now=day(1, minute=1))
    if ran:
        await record_run(db, a.id, SOLUTION, passed=True, started_at=day(1, minute=9))
    await practice(db, now=day(2), saved_code=SOLUTION, saved_at=day(1, minute=5))
    renamed = SOLUTION.replace("seen", "known")
    a = await record_run(db, a.id, renamed, passed=True, started_at=day(2, minute=5))
    assert a.passed_independent is False


async def test_a_saved_solution_left_open_overnight_is_not_recall(db):
    """The editor opens the attempt again on a new day, with the file on the screen."""
    await solved_before(db, TWO_SUM)
    a = await practice(db, saved_code=SOLUTION, saved_at=day(1))
    await practice(db, now=day(2), saved_code=SOLUTION, saved_at=day(1))
    renamed = SOLUTION.replace("seen", "known")
    a = await record_run(db, a.id, renamed, passed=True, started_at=day(2, minute=5))
    assert a.passed_independent is False


async def test_a_claimed_problem_has_no_saved_solution(db):
    """After "I know this", an unfinished file is still the learner's own work."""
    await record_self_report(db, "default", TWO_SUM, now=day(1))
    a = await practice(db, now=day(3), saved_code=DRAFT, saved_at=day(1))
    assert a.solutions_shown == []


async def test_syntax_error_keeps_the_last_draft(learner):
    await learner.run(passed=False, code=DRAFT)
    for broken in ("def two_sum(nums, target)\n  return", "", STARTER):
        await learner.run(passed=False, code=broken)
    assert learner.attempt.draft_code == DRAFT
    await learner.run(passed=False, code=OTHER_SOLUTION)
    assert learner.attempt.draft_code == OTHER_SOLUTION


async def test_a_later_failing_run_keeps_the_pass(learner):
    await learner.run()
    passed_at = learner.attempt.passed_at
    await learner.run(passed=False, code=DRAFT)
    assert (learner.attempt.passed_at, learner.attempt.passed_independent) == (
        passed_at,
        True,
    )


async def test_two_tabs_get_the_same_attempt(db):
    opened = await asyncio.gather(*(practice(db) for _ in range(4)))
    assert len({a.id for a in opened}) == 1
    assert len(await db.get_attempts("default")) == 1


async def test_open_review_from_before_the_upgrade(db):
    session, item = await queue_session(db)
    first = await session_attempt(db, session, now=day(1))
    second = await session_attempt(db, session, now=day(1, minute=1))
    assert first.id == second.id == item["key"]
    assert (first.kind, first.status, first.solutions_shown) == ("review", "open", [])
    assert len(await db.get_attempts("default")) == 1


async def test_old_relearning_slot_has_a_shown_solution(db):
    session, _ = await queue_session(db, activity="relearning")
    attempt = await session_attempt(db, session, now=day(1))
    assert [s["kind"] for s in attempt.solutions_shown] == ["walkthrough"]


async def test_a_slot_finished_before_the_upgrade_gets_no_attempt(db):
    session, _ = await queue_session(db, status="independent")
    assert await session_attempt(db, session, now=day(1)) is None
    assert await db.get_attempts("default") == []


async def test_session_attempt_without_a_queue(db):
    session = await db.create_session(current_quest=TWO_SUM)
    attempt = await session_attempt(db, session, now=day(1))
    assert (attempt.kind, attempt.quest_id) == ("practice", TWO_SUM)
    empty = await db.create_session()
    assert await session_attempt(db, empty, now=day(1)) is None


async def test_solution_shown_while_tests_run(learner):
    a = await learner.open()
    started = learner.now
    await learner.show()
    a = await record_run(learner.db, a.id, SOLUTION, passed=True, started_at=started)
    assert a.passed_independent is True


async def test_solution_in_another_session_counts_today(learner):
    await learner.show()
    await learner.review()
    await learner.points("approach")
    assert learner.attempt.explanation["approach"]["independent"] is False


async def test_independent_evidence_replaces_assisted_evidence_only(learner):
    await learner.show()
    await learner.points("why")
    await learner.run()
    learner.day(2)
    await learner.points("why")
    await learner.run(code=OTHER_SOLUTION)
    attempt = learner.attempt
    assert attempt.explanation["why"]["independent"] is True
    assert attempt.passed_independent is True
    first = (attempt.explanation["why"]["at"], attempt.passed_at)
    learner.day(3)
    await learner.show()
    await learner.points("why")
    await learner.run()
    attempt = learner.attempt
    assert (attempt.explanation["why"]["at"], attempt.passed_at) == first
    assert attempt.passed_independent is True


async def test_unknown_values_are_rejected(learner):
    attempt = await learner.open()
    with pytest.raises(ValueError, match="kind"):
        await record_solution_shown(learner.db, attempt.id, "hint")
    with pytest.raises(ValueError, match="point"):
        await learner.points("vibes")


async def test_finished_attempt_takes_no_evidence_but_keeps_exposure(learner):
    attempt = await learner.open()
    done = attempt.model_copy(update={"status": "finished"})
    await learner.db.update_attempt(done)
    with pytest.raises(AttemptConflictError):
        await record_points(
            learner.db, done.id, list(POINTS), message_id="m", said_at=day(1)
        )
    with pytest.raises(AttemptConflictError):
        await record_run(learner.db, done.id, SOLUTION, passed=True, started_at=day(1))
    shown = await record_solution_shown(learner.db, done.id, "code", now=day(1))
    assert len(shown.solutions_shown) == 1
