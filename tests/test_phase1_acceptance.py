"""The acceptance scenarios of Phase 1, told as a learner's days.

The numbers are those of the design document. Scenarios 9 and 12 belong to
Phase 2, and scenario 11 belongs to Phase 3.
"""

from datetime import timedelta

import pytest

from dsa_coach.curriculum import load_all_problems
from dsa_coach.domain.credit import EVIDENCE_WEIGHT
from dsa_coach.domain.memory_decay import classify_memory_state, current_recall
from dsa_coach.domain.readiness import review_due_date
from dsa_coach.services.attempts import open_practice
from dsa_coach.services.dashboard_service import get_dashboard_summary
from dsa_coach.storage.db import Database
from tests.attempt_helpers import SOLUTION, TWO_SUM, Learner, day, solved_before


@pytest.fixture
async def db(tmp_path):
    async with Database(tmp_path / "coach.db") as database:
        yield database


@pytest.fixture
def learner(db):
    return Learner(db)


async def memory(learner: Learner) -> str:
    completion = await learner.completion()
    assert completion is not None
    recall = current_recall(completion, await learner.events(), learner.today)
    return classify_memory_state(recall)


async def due_in(learner: Learner) -> int:
    c = await learner.completion()
    assert c is not None
    due = review_due_date(c.completed_at, c.last_reviewed, c.next_review_in)
    return (due - learner.today).days


async def interview_ready(learner: Learner) -> None:
    """The example of the design: day 1, 2, 4 and 10."""
    await learner.show("algorithm")
    learner.day(2)
    await learner.points()
    assert (await learner.finish()).credit == "explained"
    learner.day(4)
    await learner.run()
    assert (await learner.finish()).credit == "coded"
    learner.day(10)
    await learner.review()
    await learner.points()
    await learner.finish()


async def test_1_and_2_questions_and_hints_cost_nothing(learner):
    # The coach has no way to record a question or a hint: only a solution.
    for text in ("Can nums be empty?", "Is it sorted?", "Give me a hint."):
        session = await learner.db.create_session(current_quest=TWO_SUM)
        await learner.db.add_message(session.id, "user", text)
        await learner.db.add_message(session.id, "assistant", "Think of a map.")
    await learner.points()
    await learner.run()
    assert (await learner.finish()).credit == "both"
    assert (await learner.state()).state == "verified"


async def test_3_a_shown_solution_alone_changes_nothing(db, learner):  # C2
    await solved_before(db, TWO_SUM)
    before = await learner.completion(), await learner.events()
    state, summary = await learner.state(), await get_dashboard_summary(db)
    await learner.show("algorithm")
    result = await learner.finish()
    assert result.status == "nothing"
    assert len(learner.attempt.solutions_shown) == 1
    assert (await learner.completion(), await learner.events()) == before
    assert await learner.state() == state
    after = await get_dashboard_summary(db)
    assert after["stats"] == summary["stats"]


async def test_4_pseudocode_then_a_pass_is_learning(learner):
    await learner.show("pseudocode")
    await learner.run()
    result = await learner.finish()
    assert (result.credit, result.state) == ("learning", "learning")
    assert await due_in(learner) == 1


async def test_5_earlier_help_has_no_later_cost(learner):
    await learner.show("code", code=SOLUTION)
    await learner.run(code=SOLUTION.replace("seen", "known"))
    assert (await learner.finish()).credit == "learning"
    learner.day(5)
    await learner.review()
    await learner.run()
    assert (await learner.finish()).credit == "coded"
    state = await learner.state()
    assert (state.state, EVIDENCE_WEIGHT[state.evidence]) == ("coded", 0.65)


async def test_6_explained_then_coded_in_another_session(learner):
    await learner.points()  # on the phone
    assert (await learner.finish()).credit == "explained"
    learner.attempt = await open_practice(
        learner.db,
        "default",
        TWO_SUM,
        session_id="computer",
        source="fast_track",
        now=learner.now + timedelta(hours=8),
    )
    learner.now += timedelta(hours=8)
    await learner.run()
    await learner.finish()
    assert (await learner.state()).state == "verified"


async def test_7_understanding_before_the_solution_is_kept(learner):
    await learner.points()
    await learner.show("code")
    assert (await learner.finish()).credit == "explained"
    assert (await learner.state()).state == "explained"


async def test_example_from_first_solution_to_interview_ready(learner):
    await interview_ready(learner)
    assert (await learner.state()).state == "interview_ready"


async def test_8_a_miss_lowers_memory_and_keeps_the_state(learner):  # C3
    await interview_ready(learner)
    learner.day(30)
    await learner.review()
    await learner.finish("missed")
    assert (await learner.state()).state == "interview_ready"
    assert await memory(learner) == "rusty"
    assert await due_in(learner) == 1
    learner.day(31)
    await learner.review()
    await learner.run()
    await learner.finish()
    assert await memory(learner) == "fresh"


async def test_10_finish_without_work_changes_nothing(learner):
    result = await learner.finish()
    assert result.status == "nothing"
    assert await learner.events() == [] and await learner.completion() is None
    assert (await learner.state()).state == "to_do"


async def test_c1_history_stays_visible_without_invented_evidence(db):
    ids = [p["problem_id"] for p in load_all_problems(None)][:117]
    await solved_before(db, *ids)
    stats = (await get_dashboard_summary(db))["stats"]
    assert (stats["total_solved"], stats["coded_count"]) == (117, 0)
    assert all([await db.get_attempts("default", i) == [] for i in ids])


async def test_c4_an_explanation_continues_after_a_break(db, learner):
    await solved_before(db, TWO_SUM, at=day(1) - timedelta(days=60))
    before = await learner.completion()
    await learner.points("approach", "why", "edge_cases")
    result = await learner.finish()
    assert result.status == "saved"
    assert await learner.completion() == before
    learner.day(6)
    learner.attempt = None  # a new session
    await learner.points("complexity")
    assert (await learner.finish()).credit == "explained"
    after = await learner.completion()
    assert after.stability_days > before.stability_days
    assert (await learner.state()).state == "explained"
