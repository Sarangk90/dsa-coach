"""One service decides credit, memory and schedule."""

import json
from datetime import date, timedelta

import pytest

from dsa_coach.domain import credit as rules
from dsa_coach.domain.memory_decay import (
    completion_retrievability,
    days_until_target_retention,
    update_stability,
)
from dsa_coach.domain.readiness import review_due_date
from dsa_coach.services.attempts import finish_attempt, record_miss, record_self_report
from dsa_coach.services.practice import AttemptConflictError, current, review
from dsa_coach.storage.db import Database
from dsa_coach.storage.models import QuestCompletion
from tests.attempt_helpers import (
    DRAFT,
    OTHER_SOLUTION,
    SOLUTION,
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


@pytest.fixture
async def old_learner(db):
    """A problem solved 30 days before day 1, with a stability of 30 days."""
    await solved_before(db, TWO_SUM)
    return Learner(db)


def due_date(completion: QuestCompletion) -> date:
    return review_due_date(
        completion.completed_at, completion.last_reviewed, completion.next_review_in
    )


def due_in(learner: Learner, completion: QuestCompletion) -> int:
    return (due_date(completion) - learner.today).days


# ==================== Rows of the memory table ====================


@pytest.mark.parametrize("credit", ["explained", "coded", "both"])
async def test_new_problem_with_a_proof(learner, credit):
    if credit != "coded":
        await learner.points()
    if credit != "explained":
        await learner.run()
    result = await learner.finish()
    c = await learner.completion()
    [event] = await learner.events()
    assert (result.status, result.credit, event.credit) == ("recorded", credit, credit)
    assert (c.stability_days, due_in(learner, c)) == (4.0, 1)
    assert c.success is (credit != "explained")
    assert event.attempt_id == learner.attempt.id
    assert result.next_review_date == "2026-03-02"
    assert result.message == "Saved. Next review 2026-03-02."


async def test_known_problem_with_a_proof(old_learner):
    before = await old_learner.completion()
    await old_learner.run()
    await old_learner.finish()
    after = await old_learner.completion()
    recall = completion_retrievability(before, old_learner.today)
    stability, peak = update_stability(30, 30, recall, success=True)
    assert (after.stability_days, after.peak_stability_days) == (stability, peak)
    assert due_in(old_learner, after) == days_until_target_retention(stability)
    assert after.review_count == before.review_count + 1


async def test_new_problem_after_a_shown_solution(learner):
    await learner.show("pseudocode")
    await learner.run()
    result = await learner.finish()
    c = await learner.completion()
    [event] = await learner.events()
    assert (result.credit, result.state, c.stability_days) == (
        "learning",
        "learning",
        1.5,
    )
    assert (due_in(learner, c), c.success) == (1, True)
    assert (event.hints_used, event.was_blind) == (1, None)  # rollback guard
    assert result.message == (
        "You worked through it with a solution. Next, recall it on your own. "
        "Next review 2026-03-02."
    )


async def test_known_problem_after_a_shown_solution(old_learner):
    await old_learner.show()
    await old_learner.points()
    assert (await old_learner.finish()).credit == "learning"
    c = await old_learner.completion()
    assert c.stability_days == pytest.approx(30 * 1.15)
    assert due_in(old_learner, c) == days_until_target_retention(c.stability_days)


async def test_same_day_passes_grow_memory_once(old_learner):
    await old_learner.run()
    await old_learner.finish()
    first = await old_learner.completion()
    for code in (OTHER_SOLUTION, DRAFT):
        await old_learner.run(code=code)
        assert (await old_learner.finish()).status == "recorded"
    assert await old_learner.completion() == first
    assert len(await old_learner.events()) == 4


async def test_a_pass_after_an_explanation_today_marks_the_problem_solved(learner):
    await learner.points()
    await learner.finish()
    before = await learner.completion()
    await learner.run()
    await learner.finish()
    after = await learner.completion()
    assert (before.success, after.success) == (False, True)
    assert after.stability_days == before.stability_days == 4.0


async def test_a_claim_today_does_not_block_a_proof_today(learner):
    await learner.finish("self_reported")
    await learner.run()
    await learner.finish()
    assert (await learner.completion()).stability_days == 4.0


async def test_shaky_with_a_proof(old_learner):
    await old_learner.review(blind=False)
    await old_learner.run()
    result = await old_learner.finish("shaky")
    c = await old_learner.completion()
    assert result.credit == "coded"
    assert c.stability_days == pytest.approx(30 * 1.15)
    assert due_in(old_learner, c) == 2


async def test_shaky_without_a_proof_is_a_claim(old_learner):
    before = await old_learner.completion()
    await old_learner.review()
    assert (await old_learner.finish("shaky")).credit == "self_reported"
    after = await old_learner.completion()
    assert after.stability_days == before.stability_days


async def test_confirmed_miss(old_learner):
    await old_learner.review()
    result = await old_learner.finish("missed")
    c = await old_learner.completion()
    event = (await old_learner.events())[-1]
    assert c.stability_days == pytest.approx(30 * 0.35)
    assert (due_in(old_learner, c), c.success) == (1, True)
    assert (event.success, event.credit, result.credit) == (False, None, None)
    assert result.message == (
        "You found something worth practising. We'll revisit it tomorrow."
    )


async def test_know_this_moves_only_the_date(old_learner):
    before = await old_learner.completion()
    result = await old_learner.finish("self_reported")
    after = await old_learner.completion()
    expected = before.model_copy(update={"next_review_in": after.next_review_in})
    assert after == expected
    assert due_date(after) == old_learner.today + timedelta(days=2)
    event = (await old_learner.events())[-1]
    assert (event.credit, event.assistance_tracked) == ("self_reported", False)
    assert result.message == "Noted. We'll check it together in 2 days."


async def test_claim_on_a_new_problem(learner):
    result = await record_self_report(learner.db, "default", TWO_SUM, now=learner.now)
    c = await learner.completion()
    assert (c.stability_days, c.success, due_in(learner, c)) == (1.0, True, 2)
    assert (result.state, (await learner.state()).evidence) == (
        "learning",
        "self_reported",
    )


async def test_partial_finish_changes_nothing_then_completes(learner):  # C4
    await learner.points("approach", "why")
    saved = await learner.finish()
    assert (saved.status, await learner.completion()) == ("saved", None)
    assert saved.message == (
        "Your work is saved. Continue any time from where you stopped."
    )
    learner.day(3)
    await learner.points("edge_cases", "complexity")
    assert (await learner.finish()).credit == "explained"


async def test_reading_a_solution_keeps_memory(old_learner):  # C2
    before = await old_learner.completion()
    await old_learner.show("code")
    result = await old_learner.finish()
    assert (result.status, len(await old_learner.events())) == ("nothing", 1)
    assert result.message == (
        "Nothing to save yet. Explain an idea or run some code first."
    )
    assert await old_learner.completion() == before


# ==================== Order, repeats and conflicts ====================


async def test_first_miss_applies_after_a_pass_today(old_learner):
    await old_learner.run()
    await old_learner.finish()
    grown = (await old_learner.completion()).stability_days
    for _ in range(2):  # the second miss of the day changes nothing more
        await old_learner.review()
        await old_learner.finish("missed")
        c = await old_learner.completion()
        assert c.stability_days == pytest.approx(grown * 0.35, abs=0.01)
        assert due_in(old_learner, c) == 1


async def test_a_claim_after_a_miss_today_keeps_the_date(old_learner):
    await old_learner.review()
    await old_learner.finish("missed")
    await old_learner.review()
    result = await old_learner.finish("self_reported")
    assert due_in(old_learner, await old_learner.completion()) == 1
    assert result.message == "Noted. Next review 2026-03-02."


async def test_same_finish_twice_writes_once(learner):
    await learner.run()
    first = await learner.finish()
    second = await learner.finish_again()
    assert first == second
    assert len(await learner.events()) == 1


async def test_two_tabs_with_different_outcomes(old_learner):
    await old_learner.review()
    await old_learner.finish("missed")
    with pytest.raises(AttemptConflictError):
        await old_learner.finish_again("self_reported")
    assert len(await old_learner.events()) == 2


async def test_a_saved_finish_can_be_repeated_and_completed(learner):
    for _ in range(2):
        assert (await learner.finish()).status == "nothing"
    await learner.run()
    assert (await learner.finish()).status == "recorded"


async def test_evidence_wins_over_a_claim(old_learner):
    await old_learner.review()
    await old_learner.run()
    assert (await old_learner.finish("self_reported")).credit == "coded"


async def test_missed_new_problem_is_scheduled_but_not_solved(learner):
    await learner.review(kind="mock")
    result = await learner.finish("missed")
    c = await learner.completion()
    assert (c.success, c.stability_days, due_in(learner, c)) == (False, 1.0, 1)
    assert (result.state, (await learner.state()).solved) == ("learning", False)
    learner.day(2)
    await learner.run()
    await learner.finish()
    assert (await learner.completion()).success is True


async def test_a_miss_never_unsolves(old_learner):
    await old_learner.review()
    await old_learner.finish("missed")
    assert (await old_learner.completion()).success is True


async def test_wrong_owner_or_outcome(learner):
    attempt = await learner.open()
    with pytest.raises(LookupError):
        await finish_attempt(learner.db, "someone", attempt.id, "progressed")
    with pytest.raises(LookupError):
        await finish_attempt(learner.db, "default", "missing", "progressed")
    with pytest.raises(ValueError, match="outcome"):
        await finish_attempt(learner.db, "default", attempt.id, "mastered")
    with pytest.raises(LookupError):
        await record_self_report(learner.db, "default", "not_a_real_problem_xyz")


# ==================== Blind evidence and the queue ====================


@pytest.mark.parametrize(
    "kind, blind, revealed, expected",
    [
        ("review", True, False, True),
        ("review", True, True, False),
        ("review", False, False, False),
        ("mock", False, False, True),
    ],
)
async def test_was_blind(old_learner, kind, blind, revealed, expected):
    attempt = await old_learner.review(blind=blind, kind=kind)
    if revealed:
        session = await old_learner.db.get_session(attempt.session_id)
        queue = session.metadata["review_queue"]
        queue[0]["revealed"] = True
        await old_learner.db.update_session_metadata(
            session.id, {"review_queue": queue}
        )
    await old_learner.run()
    await old_learner.finish()
    assert (await old_learner.events())[-1].was_blind is expected
    assert old_learner.attempt.was_blind is expected


@pytest.mark.parametrize(
    "work, outcome, status, finished",
    [
        ("run", "progressed", "independent", True),
        ("assisted", "progressed", "assisted", True),
        (None, "missed", "miss", True),
        (None, "self_reported", "self_reported", True),
        (None, "progressed", "pending", False),
        ("point", "progressed", "pending", False),
    ],
)
async def test_queue_item_follows_the_result(
    old_learner, work, outcome, status, finished
):
    db, attempt = old_learner.db, await old_learner.review()
    if work == "assisted":
        await old_learner.show()
    if work in ("run", "assisted"):
        await old_learner.run(code=SOLUTION)
    if work == "point":
        await old_learner.points("why")
    for _ in range(2):  # a repeated request gives the same answer
        result = await review(
            db,
            "default",
            TWO_SUM,
            session_id=attempt.session_id,
            success=True,
            next_review_in_days=None,
            outcome=outcome,
        )
    session = await db.get_session(attempt.session_id)
    item = current(session)
    assert item is not None
    assert item["status"] == status
    assert (session.metadata["warmup_state"] == "done") is finished
    assert item.get("next_review_date") == result.next_review_date


async def test_full_example_reaches_interview_ready(learner):
    await learner.show()
    assert (await learner.state()).state == "to_do"
    learner.day(2)
    await learner.points()
    await learner.finish()
    assert (await learner.state()).state == "explained"
    learner.day(4)
    await learner.run()
    await learner.finish()
    assert (await learner.state()).state == "verified"
    learner.day(10)
    await learner.review()
    await learner.run(code=SOLUTION)
    await learner.finish()
    assert (await learner.state()).state == "interview_ready"
    assert day(10).date() == learner.today


async def test_a_late_finish_counts_from_the_day_of_the_proof(old_learner):
    """Saving on day 40 is not a recall on day 40."""
    await old_learner.run()
    old_learner.day(40)
    result = await old_learner.finish()
    c = await old_learner.completion()
    assert (result.credit, c.last_reviewed.date()) == ("coded", day(1).date())
    assert (await old_learner.events())[-1].event_date.date() == day(1).date()


async def test_a_late_finish_of_a_new_problem_asks_for_a_review(learner):
    await learner.run()
    learner.day(40)
    result = await learner.finish()
    assert (result.credit, result.state) == ("coded", "coded")
    assert "ready for a review" in result.message


async def test_a_late_finish_does_not_undo_a_newer_result(old_learner):
    await old_learner.run()
    practice = old_learner.attempt
    old_learner.day(20)
    await old_learner.review()
    await old_learner.finish("missed")
    before = await old_learner.completion()
    old_learner.day(21)
    old_learner.attempt = practice
    await old_learner.finish()
    after = await old_learner.completion()
    assert (after.last_reviewed, after.stability_days, after.next_review_in) == (
        before.last_reviewed,
        before.stability_days,
        before.next_review_in,
    )


async def test_shaky_counts_two_days_from_the_click(old_learner):
    await old_learner.run()
    old_learner.day(10)
    result = await old_learner.finish("shaky")
    assert result.next_review_date == day(12).date().isoformat()


async def test_points_before_and_after_a_solution_finish_as_learning(learner):
    await learner.points("approach", "why")
    await learner.run()
    await learner.finish()
    learner.day(2)
    await learner.show()
    await learner.points("edge_cases", "complexity")
    assert (await learner.finish()).credit == "learning"


async def test_a_pass_and_then_a_miss_is_solved(learner):
    await learner.run()
    result = await learner.finish("missed")
    assert (result.state, (await learner.state()).solved) == ("coded", True)
    [event] = await learner.events()
    assert (event.event_type, event.success) == ("review", False)


async def test_finish_after_only_the_saved_solution_says_what_to_do(old_learner):
    await old_learner.open(saved_code=SOLUTION)
    await old_learner.run()
    result = await old_learner.finish()
    assert result.status == "nothing" and "Blank Slate" in result.message


# ==================== The result card ====================

RECEIPT_KEYS = {
    "attempt_id",
    "status",
    "credit",
    "state",
    "next_review_date",
    "message",
    "memory_summary",
}
ALONE = "Last time you used a solution. This time you did it alone."


@pytest.fixture
def released(monkeypatch):
    monkeypatch.setattr(rules, "EXPLAINED_RELEASED", True)


async def receipts(db) -> list[dict]:
    async with db.conn.execute("SELECT result FROM attempt_receipts") as cursor:
        return [json.loads(row[0]) async for row in cursor]


async def test_repeated_finish_returns_the_same_card(learner, released):
    await learner.points()
    first = await learner.finish()
    assert first.card["headline"] == "You understood Two Sum!"
    assert first.card["next_step"] == "Next, implement it in the editor."
    done = learner.attempt
    learner.day(9)
    await learner.run()  # later work, in the next attempt
    await learner.finish()
    learner.attempt = done
    assert (await learner.finish_again()).card == first.card


async def test_receipt_keeps_seven_fields(learner, db):
    """Phase 1 fails on a receipt with an unknown field."""
    await learner.run()
    result = await learner.finish()
    assert result.card
    session = await db.create_session()
    for success in (True, False):
        reviewed = await review(
            db,
            "default",
            TWO_SUM,
            session_id=session.id,
            success=success,
            key=f"key-{success}",
            outcome="self_reported" if success else "missed",
        )
        assert reviewed is not None and reviewed.card is None
    rows = await receipts(db)
    assert len(rows) == 3
    assert all(set(row) == RECEIPT_KEYS for row in rows)


async def test_phase1_receipt_without_card_still_loads(learner):
    await learner.run()
    await learner.finish()
    [row] = await receipts(learner.db)
    assert "card" not in row
    assert (await learner.finish_again()).card["done"] == ["Passed all the tests"]


async def test_review_and_practice_return_a_card(old_learner, db):
    attempt = await old_learner.review()
    result = await review(
        db, "default", TWO_SUM, session_id=attempt.session_id, success=False
    )
    assert result is not None and result.card is not None
    assert result.card["headline"] == "You found something worth practising."
    old_learner.attempt = None
    await old_learner.run(passed=False)
    saved = await old_learner.finish()
    assert (saved.status, saved.card["headline"]) == (
        "saved",
        "Good progress on Two Sum.",
    )


async def test_result_without_an_attempt_has_no_card(db):
    assert (await record_self_report(db, "default", TWO_SUM)).card is None
    assert (await record_miss(db, "default", TWO_SUM)).card is None


async def test_note_after_a_solution_shows_once(learner):
    await learner.show()
    await learner.run()
    assert (await learner.finish()).card["note"] == ""
    learner.day(2)
    await learner.run(code=OTHER_SOLUTION)
    assert (await learner.finish()).card["note"] == ALONE
    learner.day(4)
    await learner.review()
    await learner.run()
    assert (await learner.finish()).card["note"] == ""


async def test_note_after_a_solution_without_a_finish(learner):
    """Many learners read a solution and close the app."""
    await learner.show()
    learner.day(2)
    await learner.run()
    assert (await learner.finish()).card["note"] == ALONE


async def test_no_note_after_reading_a_better_solution(learner):
    await learner.run()
    await learner.finish()
    await learner.show()  # the same day, after an independent pass
    learner.day(3)
    await learner.run(code=OTHER_SOLUTION)
    assert (await learner.finish()).card["note"] == ""


async def test_no_note_after_only_the_saved_solution(learner):
    await learner.show("saved_solution")
    learner.day(2)
    await learner.run()
    assert (await learner.finish()).card["note"] == ""


async def test_welcome_back_only_for_the_first_result(learner, db):
    await learner.run()
    assert (await learner.finish()).card["note"] == ""
    learner.day(30)
    await learner.review()
    await learner.run()
    assert (await learner.finish()).card["note"] == "Good to see you again."
    other = Learner(db, "arrays_hashing_group_anagrams")
    other.day(30)
    await other.run(passed=False)
    assert (await other.finish("missed")).card["note"] == ""


async def test_interview_ready_headline(learner, released):
    await learner.points()
    await learner.run()
    await learner.finish()
    learner.day(8)
    await learner.review()
    await learner.run()
    ready = "You recalled Two Sum on your own after a break!"
    assert (await learner.finish()).card["headline"] == ready
    assert (await learner.finish_again()).card["headline"] == ready
    learner.day(20)
    await learner.review()
    await learner.run()
    assert (await learner.finish()).card["headline"] != ready


async def test_a_second_finish_shows_the_same_result(learner):
    """After Finish, the editor opens the next attempt. It is still empty."""
    await learner.run()
    first = await learner.finish()
    second = await learner.finish()
    assert learner.attempt.id != first.attempt_id
    assert second == first
    assert len(await learner.events()) == 1
    learner.day(2)
    assert (await learner.finish()).status == "nothing"
