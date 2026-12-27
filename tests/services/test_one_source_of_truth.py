"""Every screen, coach tool and milestone reads the same problem states."""

from datetime import date, datetime, timedelta

import pytest

from dsa_coach.ai.student_context import build_student_context
from dsa_coach.curriculum import load_all_problems
from dsa_coach.domain import credit
from dsa_coach.domain.credit import POINTS
from dsa_coach.domain.mastery import compute_pattern_mastery
from dsa_coach.services.attempts import (
    finish_attempt,
    open_practice,
    record_miss,
    record_points,
    record_self_report,
    record_solution_shown,
)
from dsa_coach.services.dashboard_service import (
    get_dashboard_summary,
    get_pattern_roadmap,
    get_pattern_roadmaps,
    get_pattern_standings,
    get_practice_matrix_async,
    get_upcoming_schedule,
)
from dsa_coach.services.mastery_service import get_problem_states
from dsa_coach.storage.db import Database
from dsa_coach.tools.pattern_learning import get_pattern_details, list_patterns
from dsa_coach.tools.quest_helpers import _recommend_next_quest
from dsa_coach.tools.session_quest import get_dashboard
from tests.attempt_helpers import TWO_SUM, prove, solved_before

USER = "default"
STACK_IDS = [
    p["problem_id"]
    for p in load_all_problems("fast_track")
    if p["pattern_id"] == "monotonic_stack"
]
FAST_TRACK_IDS = [p["problem_id"] for p in load_all_problems("fast_track")]
NEETCODE_IDS = [p["problem_id"] for p in load_all_problems("neetcode_150")]


@pytest.fixture
async def db(tmp_path):
    async with Database(tmp_path / "one.db") as database:
        yield database


async def code_it(db, quest_id=TWO_SUM):
    attempt = await prove(db, quest_id)
    return await finish_attempt(db, USER, attempt.id, "progressed")


async def explain_it(db, quest_id):
    attempt = await open_practice(
        db, USER, quest_id, session_id=None, source="fast_track"
    )
    await record_points(
        db, attempt.id, list(POINTS), message_id="m", said_at=datetime.now()
    )


async def stats(db, source="fast_track"):
    return (await get_dashboard_summary(db, source=source))["stats"]


async def arrays_roadmap(db):
    roadmap = await get_pattern_roadmap(db, USER, "arrays_hashing")
    assert roadmap is not None
    return roadmap


async def test_117_style_history_stays_visible(db):
    await solved_before(db, *FAST_TRACK_IDS[:3], *NEETCODE_IDS[:2])
    s = await stats(db)
    assert (s["total_solved"], s["completed"], s["earlier_solves"]) == (5, 3, 5)
    assert s["coded_count"] == s["verified_count"] == s["interview_ready_count"] == 0
    states = await get_problem_states(db, USER)
    assert {s.state for s in states.values()} == {"learning"}


async def test_every_list_marks_an_earlier_solve(db):
    # Due now, and due within the next days.
    now = datetime.now()
    await solved_before(db, TWO_SUM)
    await solved_before(db, FAST_TRACK_IDS[-1], at=now - timedelta(days=1))
    [due] = (await get_dashboard_summary(db))["review_batch"]["today"][:1]
    days = (await get_upcoming_schedule(db))["days"]
    planned = [i for d in days for i in d["items"]]
    matrix = await get_practice_matrix_async(db)
    rows = [p for pat in matrix["patterns"] for p in pat["problems"]]
    assert due["earlier_solve"] is True
    assert planned and all(i["earlier_solve"] for i in planned)
    assert sum(r["earlier_solve"] for r in rows) == 2


async def test_every_reader_shows_the_same_state(db):
    await code_it(db)
    standing = (await get_pattern_standings(db, USER))["arrays_hashing"]
    assert (standing.solved, standing.coded, standing.total) == (1, 1, 6)
    assert 0 < standing.score < 40
    assert (standing.interview_ready, standing.mastered) == (0, False)

    roadmap = await arrays_roadmap(db)
    [row] = [p for p in roadmap["problems"] if p["problem_id"] == TWO_SUM]
    assert row["mastery_state"] == "coded"
    assert (roadmap["solved"], roadmap["progress"]) == (1, standing.score)

    matrix = await get_practice_matrix_async(db)
    [arrays] = [p for p in matrix["patterns"] if p["pattern_id"] == "arrays_hashing"]
    [cell] = [p for p in arrays["problems"] if p["problem_id"] == TWO_SUM]
    assert (cell["mastery_state"], arrays["done"]) == ("coded", 1)

    [weak] = (await get_dashboard(db)).data["weak_patterns"]
    assert (weak["progress"], weak["quests_completed"]) == (standing.score, 1)

    [listed] = [
        p for p in (await list_patterns(db)).data if p["pattern_id"] == "arrays_hashing"
    ]
    details = (await get_pattern_details(db, "arrays_hashing")).data["progress"]
    for shown in (listed, details):
        assert (shown["progress"], shown["quests_completed"]) == (standing.score, 1)
        assert shown["mastered"] is False

    context = await build_student_context(db, USER)
    assert f"Arrays Hashing: {standing.score}% (1 of 6 solved, 1 coded)" in context


def score(evidence, recalls, total=19, **kwargs):
    return compute_pattern_mastery(
        total_problems=total,
        evidence=evidence + ["none"] * (total - len(evidence)),
        recalls=recalls,
        concepts_understood=0,
        concepts_total=kwargs.pop("concepts_total", 4),
        recurring_mistakes=0,
        **kwargs,
    )


def test_one_verified_problem_of_19_is_5_percent():
    assert score(["verified"], [1.0]).overall == 5


def test_memory_points_use_all_problems_and_ignore_claims():
    assert score(["coded"], [1.0], total=10).retention == 3
    claim = score(["self_reported"], [], total=1, concepts_total=0)
    assert (claim.overall, claim.tier) == (0, "unseen")


async def test_miss_keeps_the_state_and_lowers_the_fresh_count(db):
    await code_it(db)
    before = await stats(db)
    await record_miss(db, USER, TWO_SUM)
    after = await stats(db)
    assert before["coded_count"] == after["coded_count"] == 1
    assert before["completed"] == after["completed"] == 1
    assert (before["memory_health"]["fresh"], after["memory_health"]["fresh"]) == (1, 0)
    assert after["memory_health"]["rusty"] == 1


async def test_a_missed_new_problem_is_not_solved(db):
    await record_miss(db, USER, TWO_SUM)
    s = await stats(db)
    assert (s["total_solved"], s["completed"], s["overall_progress"]) == (0, 0, 0)
    assert (await arrays_roadmap(db))["solved"] == 0
    assert "1 of 6 solved" not in await build_student_context(db, USER)


async def test_claim_adds_nothing_even_without_concepts(db):
    before = await get_pattern_standings(db, USER, None)
    for quest_id in (TWO_SUM, NEETCODE_IDS[0]):
        await record_self_report(db, USER, quest_id)
    after = await get_pattern_standings(db, USER, None)
    assert {p: s.score for p, s in after.items()} == {
        p: s.score for p, s in before.items()
    }
    s = await stats(db)
    assert (s["readiness_score"], sum(s["memory_health"].values())) == (0, 0)


async def test_blind_scores_ignore_help_and_claims(db):
    await code_it(db)
    at = datetime.now() - timedelta(hours=1)
    for value, success in (("learning", True), ("self_reported", True)):
        await db.add_practice_event(
            USER,
            TWO_SUM,
            "arrays_hashing",
            "review",
            success=success,
            event_date=at,
            assistance_tracked=True,
            was_blind=True,
            credit=value,
        )
    assert (await stats(db))["cold_recall_rate"] is None
    before = (await arrays_roadmap(db))["progress"]
    await db.add_practice_event(
        USER,
        TWO_SUM,
        "arrays_hashing",
        "review",
        event_date=at,
        assistance_tracked=True,
        was_blind=True,
        credit="coded",
    )
    assert (await stats(db))["cold_recall_rate"] == 100
    assert (await arrays_roadmap(db))["progress"] > before


@pytest.mark.parametrize("released", [True, False])
async def test_milestone_needs_every_testable_problem_verified(
    db, monkeypatch, released
):
    monkeypatch.setattr(credit, "EXPLAINED_RELEASED", released)
    first, last = STACK_IDS
    await explain_it(db, first)
    await code_it(db, first)
    assert await db.get_recent_milestones(USER) == []
    await explain_it(db, last)
    for _ in range(2):  # a second pass awards nothing new
        await code_it(db, last)
    won = await db.get_recent_milestones(USER)
    assert [(m["type"], m["pattern_id"]) for m in won] == (
        [("pattern_mastered", "monotonic_stack")] if released else []
    )
    standing = (await get_pattern_standings(db, USER))["monotonic_stack"]
    assert (standing.coded, standing.mastered) == (2, released)


async def test_later_patterns_stay_unlocked_for_old_solves(db):
    """Old solves have no proof, but they still open the next patterns."""
    arrays = [q for q in FAST_TRACK_IDS if q.startswith("arrays_hashing_")]
    at = datetime.now() - timedelta(days=1)
    await solved_before(db, *arrays, at=at)
    await db.conn.execute("UPDATE quest_completions SET pattern_id = 'arrays_hashing'")
    await db.conn.commit()
    quest = await _recommend_next_quest(db, USER)
    assert quest is not None
    assert quest["pattern"] != "arrays_hashing"


async def test_nobody_uses_the_old_pattern_table(db):
    """The table stays for old data. Nothing reads it and nothing writes to it."""
    await db.conn.execute(
        "INSERT INTO pattern_progress (id, pattern_id, progress, last_practiced,"
        " mastered) VALUES ('x', 'arrays_hashing', 99, '2020-01-01T00:00:00', 1)"
    )
    await db.conn.commit()
    await code_it(db)
    expected = await get_pattern_standings(db, USER)
    assert await get_pattern_standings(db, USER) == expected
    percent = expected["arrays_hashing"].score
    assert (await get_dashboard(db)).data["weak_patterns"][0]["progress"] == percent
    details = (await get_pattern_details(db, "arrays_hashing")).data["progress"]
    assert (details["progress"], details["mastered"]) == (percent, False)
    assert "99%" not in await build_student_context(db, USER)
    assert details["last_practiced"].startswith(date.today().isoformat())
    async with db.conn.execute(
        "SELECT progress, last_practiced, mastered FROM pattern_progress"
    ) as cursor:
        rows = [tuple(row) for row in await cursor.fetchall()]
    assert rows == [(99, "2020-01-01T00:00:00", 1)]


async def test_last_practised_comes_from_real_practice(db):
    """A miss is practice. A claim ("I solved it somewhere else") is not."""
    old = datetime.now() - timedelta(days=5)
    await solved_before(db, TWO_SUM, at=old)
    await record_self_report(db, USER, STACK_IDS[0])
    await record_self_report(db, USER, TWO_SUM)
    assert await db.get_last_practised(USER) == {"arrays_hashing": old}
    assert await db.get_last_practised("someone_else") == {}
    listed = (await list_patterns(db, sort_by="last_practiced")).data
    assert listed[0]["pattern_id"] == "arrays_hashing"
    assert listed[0]["last_practiced"] == old.isoformat()
    assert {p["last_practiced"] for p in listed[1:]} == {None}

    await record_miss(db, USER, STACK_IDS[0])
    listed = (await list_patterns(db, sort_by="last_practiced")).data
    assert listed[0]["pattern_id"] == "monotonic_stack"


async def test_interview_ready_counts_only_fresh_memory(db, monkeypatch):
    monkeypatch.setattr(credit, "EXPLAINED_RELEASED", True)
    await explain_it(db, TWO_SUM)
    await code_it(db)
    # Move everything 6 days back, then recall it blind today.
    back = timedelta(days=6)
    for a in await db.get_attempts(USER, TWO_SUM):
        points = {
            p: {**e, "at": (datetime.fromisoformat(e["at"]) - back).isoformat()}
            for p, e in a.explanation.items()
        }
        await db.update_attempt(
            a.model_copy(
                update={"explanation": points, "passed_at": a.passed_at - back}
            )
        )
    await db.conn.execute(
        "UPDATE practice_events SET event_date = ?",
        ((datetime.now() - back).isoformat(),),
    )
    await db.add_practice_event(
        USER,
        TWO_SUM,
        "arrays_hashing",
        "review",
        assistance_tracked=True,
        was_blind=True,
        credit="coded",
    )
    assert (await stats(db))["interview_ready_count"] == 1
    await record_miss(db, USER, TWO_SUM)
    s = await stats(db)
    assert (s["interview_ready_count"], s["verified_count"]) == (0, 1)
    # Memory went down, but the achievement stays.
    assert (await get_problem_states(db, USER))[TWO_SUM].state == "interview_ready"


async def test_a_claim_is_not_practice_in_the_matrix_or_the_week(db):
    await solved_before(db, TWO_SUM, at=datetime.now() - timedelta(days=40))
    await record_miss(db, USER, TWO_SUM)
    await record_self_report(db, USER, TWO_SUM)
    matrix = await get_practice_matrix_async(db)
    rows = [p for pat in matrix["patterns"] for p in pat["problems"]]
    [row] = [p for p in rows if p["problem_id"] == TWO_SUM]
    assert row["cells"][matrix["today"]] == "review_fail"
    assert not {"mistakes", "cell_events", "first_solved"} & row.keys()
    assert all("concept_notes" not in pattern for pattern in matrix["patterns"])
    assert (await stats(db))["weekly_reps"] == 1


async def test_a_claim_does_not_hide_the_last_miss(db):
    await solved_before(db, TWO_SUM, at=datetime.now() - timedelta(days=40))
    await record_miss(db, USER, TWO_SUM, now=datetime.now() - timedelta(days=5))
    await record_self_report(db, USER, TWO_SUM, now=datetime.now() - timedelta(days=4))
    due = (await get_dashboard_summary(db))["review_batch"]["today"]
    assert [d["last_failed"] for d in due if d["quest_id"] == TWO_SUM] == [True]


@pytest.mark.parametrize("track", ["fast_track", "neetcode_150"])
@pytest.mark.parametrize("solves", [0, 1, 5, 20])
async def test_home_and_coach_suggest_the_same_problem(db, track, solves):
    for _ in range(solves):
        quest = await _recommend_next_quest(db, USER, track)
        assert quest is not None
        await solved_before(db, quest["id"], at=datetime.now())
    home = (await get_dashboard_summary(db, source=track))["next_up"]
    quest = await _recommend_next_quest(db, USER, track)
    assert quest is not None and home["kind"] == "practice"
    assert home["quest_id"] == quest["id"]


async def test_the_reason_for_a_review_names_no_days(db):
    await solved_before(db, TWO_SUM, at=datetime.now() - timedelta(days=40))
    home = (await get_dashboard_summary(db))["next_up"]
    assert (home["kind"], home["reason"]) == ("review", "Due for review")


async def finish_with(db, quest_id, points, outcome="missed"):
    """Finish a practice attempt that has these explanation points."""
    attempt = await open_practice(
        db, USER, quest_id, session_id=None, source="fast_track"
    )
    if points:
        await record_points(
            db, attempt.id, points, message_id="m", said_at=datetime.now()
        )
    await finish_attempt(db, USER, attempt.id, outcome)


@pytest.mark.parametrize("released", [True, False])
async def test_pattern_row_counts(db, monkeypatch, released):
    monkeypatch.setattr(credit, "EXPLAINED_RELEASED", released)
    arrays = [q for q in FAST_TRACK_IDS if q.startswith("arrays_hashing_")]
    await solved_before(db, arrays[1])
    await explain_it(db, arrays[2])
    await code_it(db)
    # A passing run counts before Finish, like the badge of the problem.
    await prove(db, "arrays_hashing_group_anagrams")
    row = await arrays_roadmap(db)
    states = [p["mastery_state"] for p in row["problems"]]
    assert row["explored"] == sum(s != "to_do" for s in states) >= 3
    assert row["coded"] == sum(s in ("coded", "verified") for s in states) == 2
    assert row["explained"] == (1 if released else 0)
    assert row["testable"] == len(arrays)
    s = await stats(db)
    assert (s["coded_count"], s["explained_count"]) == (2, 1 if released else None)


async def test_neetcode_only_patterns_have_no_tests(db):
    rows = await get_pattern_roadmaps(db, USER, "neetcode_150")
    greedy = next(r for r in rows if r["pattern_id"] == "greedy")
    assert greedy["testable"] == 0
    assert greedy["total"] > 0


async def test_practise_next_reads_the_finished_attempts(db, monkeypatch):
    monkeypatch.setattr(credit, "EXPLAINED_RELEASED", True)
    arrays = [q for q in FAST_TRACK_IDS if q.startswith("arrays_hashing_")]

    async def text():
        return (await arrays_roadmap(db))["practise_next"]

    await code_it(db, arrays[0])  # a pass with code only does not count
    await finish_with(db, arrays[1], ["approach", "why", "complexity"])
    await finish_with(db, arrays[2], ["approach"], "self_reported")
    assert await text() is None
    await finish_with(db, arrays[3], ["approach", "why", "complexity"])
    assert await text() == "You often leave out the edge cases. Practise that next."
    await db.add_mistake(USER, arrays[3], "arrays_hashing", "edge", "Empty list.")
    monkeypatch.setattr(credit, "EXPLAINED_RELEASED", False)
    assert await text() is None


async def test_a_point_from_an_earlier_attempt_is_not_missing(db, monkeypatch):
    monkeypatch.setattr(credit, "EXPLAINED_RELEASED", True)
    await finish_with(db, TWO_SUM, ["approach", "why"])
    for _ in range(4):  # each later attempt continues the explanation
        await finish_with(db, TWO_SUM, ["edge_cases", "complexity"], "shaky")
    row = await arrays_roadmap(db)
    # Only the first attempt had missing points.
    assert row["practise_next"] is None


async def test_problems_that_are_now_done_alone(db, monkeypatch):
    now = datetime.now()
    attempt = await open_practice(
        db, USER, TWO_SUM, session_id=None, source="fast_track"
    )
    await record_solution_shown(
        db, attempt.id, "algorithm", now=now - timedelta(days=3)
    )
    assert (await stats(db))["alone_after_help"] == 0
    await prove(db)
    assert (await stats(db))["alone_after_help"] == 1
    assert (await stats(db, "neetcode_150"))["alone_after_help"] == 1
