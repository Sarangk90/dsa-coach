"""The coach records evidence. It never decides the credit."""

import json
import re
from pathlib import Path

import pytest

from dsa_coach.agent.sdk_agent import SDKCoachAgent
from dsa_coach.agent.workflows import TOOL_AVAILABILITY, SessionMode
from dsa_coach.ai.client import LLMResponse, StreamChunk, ToolCall
from dsa_coach.domain.credit import POINTS
from dsa_coach.services.attempts import (
    finish_attempt,
    peek_attempt,
    session_attempt,
)
from dsa_coach.services.practice import practice_activity, slot
from dsa_coach.storage.db import Database
from dsa_coach.tools.progress_review import manage_solution
from dsa_coach.tools.registry import ToolRegistry
from tests.attempt_helpers import (
    SOLUTION,
    TWO_SUM,
    prove,
    queue_session,
    solved_before,
)

FULL_EXPLANATION = (
    "I keep a hashmap of numbers I saw. For each number I look up the complement, "
    "so one pass is enough. Duplicates work because I check before I insert. "
    "o of n time o of n space"
)
EVIDENCE_TOOLS = {"show_solution", "record_explanation"}


class Coach:
    """A coach with a scripted model. Tools run for real."""

    def __init__(self, db, agent, monkeypatch):
        self.db, self.agent = db, agent
        self.script: list[LLMResponse] = []
        self.offered: set[str] = set()
        self.prompt = ""

        async def stream(**kwargs):
            self.offered = {t["name"] for t in kwargs["tools"]}
            self.prompt = str(kwargs["system_prompt"])
            response = self.script.pop(0)
            if response.content:
                yield StreamChunk(type="text_delta", text=response.content)
            yield StreamChunk(type="response_complete", response=response)

        monkeypatch.setattr("dsa_coach.ai.client.stream_ai_response_with_tools", stream)

    async def turn(self, text: str, *, reply: str = "Ok.", tools=()) -> list[dict]:
        """Send a message. Return the result of each tool call."""
        calls = [
            ToolCall(id=f"t{i}", name=name, arguments=args)
            for i, (name, args) in enumerate(tools)
        ]
        self.script = [LLMResponse(content=reply)]
        if calls:
            self.script.insert(0, LLMResponse(content="", tool_calls=calls))
        events = [e async for e in self.agent.run_stream(text)]
        assert not [e for e in events if e.type == "error"], events
        return [e.data for e in events if e.type == "tool_result"]

    async def attempt(self):
        session = await self.db.get_session(self.agent.session.session.id)
        return await session_attempt(self.db, session)

    async def finish(self, outcome="progressed"):
        attempt = await self.attempt()
        return await finish_attempt(self.db, "default", attempt.id, outcome)


@pytest.fixture
async def db(tmp_path):
    async with Database(tmp_path / "coach.db") as database:
        yield database


@pytest.fixture
async def coach(db, tmp_path, monkeypatch):
    agent = SDKCoachAgent(db=db, solutions_dir=tmp_path / "solutions")
    await agent.initialize()
    await agent.set_mode(
        SessionMode.PRACTICING, pattern_id="arrays_hashing", quest_id=TWO_SUM
    )
    return Coach(db, agent, monkeypatch)


@pytest.fixture
async def reviewer(db, tmp_path, monkeypatch):
    session = await queue_session(db)
    agent = SDKCoachAgent(db=db, solutions_dir=tmp_path / "solutions")
    await agent.resume_session(session.id)
    return Coach(db, agent, monkeypatch)


def explain(*points: str, ago: int = 0):
    args: dict = {"points": list(points or POINTS)}
    return ("record_explanation", args | ({"messages_ago": ago} if ago else {}))


async def test_questions_and_hints_leave_full_credit(coach):  # scenarios 1, 2
    for text in ["Can the array be empty?", "Is O(n^2) too slow?", "I need a hint"]:
        await coach.turn(text, reply="Think about what a hashmap lets you look up.")
    [result] = await coach.turn(FULL_EXPLANATION, tools=[explain()])
    assert result["success"], result
    assert (await coach.finish()).credit == "explained"


async def test_solution_first_then_explanation_is_learning(coach):  # scenario 3
    await coach.turn("Show me", tools=[("show_solution", {"kind": "algorithm"})])
    await coach.turn(FULL_EXPLANATION, tools=[explain()])
    assert (await coach.finish()).credit == "learning"


async def test_explanation_then_solution_in_the_same_turn(coach):  # scenario 7
    await coach.turn(
        FULL_EXPLANATION + " Now show me the code.",
        tools=[("show_solution", {"kind": "code"}), explain()],
    )
    attempt = await coach.attempt()
    assert [s["kind"] for s in attempt.solutions_shown] == ["code"]
    assert (await coach.finish()).credit == "explained"


async def test_short_dictated_point_is_accepted(coach):  # scenario 12
    [result] = await coach.turn("o of n time o of n space", tools=[explain(POINTS[-1])])
    assert result["success"]
    assert result["data"]["accepted"] == [POINTS[-1]]
    assert result["data"]["missing"] == list(POINTS[:-1])


async def test_accepted_points_reach_the_next_prompt(coach):
    await coach.turn("I use a hashmap", tools=[explain("approach")])
    await coach.turn("What else?")
    assert "do not ask for these again" in coach.prompt
    line = next(x for x in coach.prompt.split("\\n") if "do not ask for these" in x)
    assert "approach" in line and line.index("approach") < line.index("Still open")


async def test_unknown_point_or_kind_is_refused(coach):
    results = await coach.turn(
        "ok",
        tools=[explain("vibes"), ("show_solution", {"kind": "hint"})],
    )
    assert [r["success"] for r in results] == [False, False]
    assert (await coach.attempt()).explanation == {}


@pytest.mark.parametrize("who", ["coach", "reviewer"])
async def test_coach_cannot_choose_credit(coach, reviewer, monkeypatch, who, db):
    coach = Coach(db, {"coach": coach, "reviewer": reviewer}[who].agent, monkeypatch)
    if who == "coach":
        tools = [("complete_quest", {"success": True, "hints_used": 0})]
    else:
        tools = [("record_review", {"quest_id": TWO_SUM, "success": True})]
    [result] = await coach.turn("I know this one", tools=tools)
    assert result["data"]["status"] == "nothing"
    assert result["data"]["missing"] == list(POINTS)
    assert await db.get_practice_events("default") == []
    assert await db.get_quest_completion("default", TWO_SUM) is None


async def test_complete_quest_saves_a_tested_solution(coach, db):
    await prove(db, session_id=coach.agent.session.session.id)
    [result] = await coach.turn("Done", tools=[("complete_quest", {})])
    assert (result["data"]["credit"], result["data"]["title"]) == ("coded", "Two Sum")
    [event] = await db.get_practice_events("default")
    assert event.credit == "coded"


async def test_unfinished_work_keeps_the_question_open(coach, db):
    await coach.turn("I use a hashmap", tools=[explain("approach")])
    [result] = await coach.turn("Done", tools=[("complete_quest", {})])
    assert result["data"]["status"] == "saved"
    session = await db.get_session(coach.agent.session.session.id)
    assert session.current_quest == TWO_SUM
    assert coach.agent.workflow.state.current_quest == TWO_SUM


async def test_coach_cannot_create_a_milestone(coach, db):
    args = {"type": "milestone", "pattern_id": "arrays_hashing"}
    [result] = await coach.turn("Yay", tools=[("record_learning", args)])
    assert result["success"] is False
    assert await db.get_recent_milestones("default") == []


async def test_lesson_in_a_review_records_the_solution(reviewer):
    await reviewer.turn("Teach me", tools=[("start_relearning", {})])
    [shown] = (await reviewer.attempt()).solutions_shown
    assert shown["kind"] == "walkthrough"
    await reviewer.turn(FULL_EXPLANATION, tools=[explain()])
    assert "record_explanation" in reviewer.offered
    assert "acknowledge_explanation" not in reviewer.offered
    assert (await reviewer.finish()).credit == "learning"


async def test_every_mode_except_a_mock_has_the_evidence_tools(coach, db):
    for mode in SessionMode:
        names = {t["name"] for t in coach.agent.get_tools_for_llm()}
        if mode != SessionMode.SIMULATING:
            await coach.agent.set_mode(mode, quest_id=TWO_SUM)
            names = {t["name"] for t in coach.agent.get_tools_for_llm()}
            assert names >= EVIDENCE_TOOLS, mode
    session = coach.agent.session.session
    session.metadata["mock_started_at"] = "2026-03-01T09:00:00"
    assert coach.agent.get_tools_for_llm() == []


async def test_no_open_problem_is_a_clear_error(db):
    session = await db.create_session()
    for name, args in (explain(), ("show_solution", {"kind": "code"})):
        result = await ToolRegistry().execute(
            name, db=db, user_id="default", session_id=session.id, **args
        )
        assert result.success is False and "start_quest" in str(result.error)


async def test_reading_a_saved_solution_is_recorded(db, tmp_path):
    session = await queue_session(db)
    path = tmp_path / "arrays_hashing" / f"{TWO_SUM}.py"
    path.parent.mkdir()
    path.write_text(SOLUTION)
    await manage_solution(
        db, "read", TWO_SUM, solutions_dir=tmp_path, session_id=session.id
    )
    [attempt] = await db.get_attempts("default", TWO_SUM)
    assert [s["kind"] for s in attempt.solutions_shown] == ["saved_solution"]


async def test_the_coach_reading_todays_work_is_not_a_shown_solution(
    coach, db, tmp_path
):
    await solved_before(db, TWO_SUM)
    attempt = await coach.attempt()
    path = tmp_path / "arrays_hashing" / f"{TWO_SUM}.py"
    path.parent.mkdir()
    path.write_text(SOLUTION)
    session_id = coach.agent.session.session.id
    await manage_solution(
        db, "read", TWO_SUM, solutions_dir=tmp_path, session_id=session_id
    )
    assert (await db.get_attempt(attempt.id)).solutions_shown == []


def test_tool_schemas_name_the_allowed_values():
    tools = {t["name"]: t for t in ToolRegistry().to_anthropic_tools()}
    text = json.dumps(tools["record_explanation"]["input_schema"])
    assert all(point in text for point in POINTS)
    for name in EVIDENCE_TOOLS | {"complete_quest", "record_review"}:
        schema = json.dumps(tools[name]["input_schema"])
        assert not re.search("hints_used|turn_|session_id", schema)


def test_prompts_do_not_mention_old_rules():
    skills = Path("dsa_coach/ai/skills")
    text = "\n".join(p.read_text() for p in skills.glob("*.md"))
    text += Path("dsa_coach/agent/sdk_agent.py").read_text()
    for old in ("hints_used", "Cold Verified", "acknowledge_explanation"):
        assert old not in text
    core = (skills / "core.md").read_text()
    assert "show_solution" in core and "record_explanation" in core


def test_prompts_let_the_explanation_come_from_the_conversation():
    skills = Path("dsa_coach/ai/skills")
    core = (skills / "core.md").read_text()
    for rule in ("messages_ago", "suggest_miss", "one open part", "checklist"):
        assert rule in core
    assert "is not an explanation" in core
    blind = (skills / "blind_review.md").read_text()
    assert "Never record a miss yourself" in blind and "suggest_miss" in blind
    for name in ("guided_practice", "sprint_15m"):
        assert "suggest_miss" in (skills / f"{name}.md").read_text()


@pytest.mark.parametrize("has_attempt", [True, False])
async def test_explaining_in_a_lesson_after_a_miss(reviewer, db, has_attempt):
    """The attempt has ended, but the lesson still records the explanation."""
    session = await db.get_session(reviewer.agent.session.session.id)
    key = session.metadata["review_queue"][0]["key"]
    if has_attempt:
        await reviewer.finish("missed")
    queue = [{**session.metadata["review_queue"][0], "status": "miss"}]
    await db.update_session_metadata(session.id, {"review_queue": queue})
    await practice_activity(db, session.id, key, "relearn")
    result = await ToolRegistry().execute(
        "record_explanation",
        db=db,
        user_id="default",
        session_id=session.id,
        turn_id="turn-1",
        points=["approach"],
    )
    assert result.success, result.error
    session = await db.get_session(session.id)
    assert session.metadata["review_queue"][0]["explained"] == "turn-1"


async def test_done_after_the_finish_button_returns_the_saved_result(coach, db):
    await prove(db, session_id=coach.agent.session.session.id)
    saved = await coach.finish()
    session = await db.get_session(coach.agent.session.session.id)
    await session_attempt(db, session)  # the editor opens the next attempt
    [result] = await coach.turn("done", tools=[("complete_quest", {})])
    assert result["success"] and result["data"]["message"] == saved.message
    assert "Not finished yet" not in str(result)
    assert len(await db.get_practice_events("default")) == 1


# ==================== Points from earlier messages ====================

GROUP_ANAGRAMS = "arrays_hashing_group_anagrams"


def switch_to(quest_id: str):
    return ("start_quest", {"quest_id": quest_id})


async def _said(coach, text: str):
    messages = await coach.db.get_messages(coach.agent.session.session.id)
    return next(m for m in messages if m.role == "user" and m.content == text)


async def test_point_from_an_earlier_message(coach):
    await coach.turn("I keep the numbers I saw in a hashmap")
    [result] = await coach.turn("What next?", tools=[explain("approach", ago=1)])
    assert result["success"], result
    message = await _said(coach, "I keep the numbers I saw in a hashmap")
    point = (await coach.attempt()).explanation["approach"]
    assert point["message_id"] == message.turn_id
    assert point["at"] == message.created_at.isoformat()


@pytest.mark.parametrize(("ago", "independent"), [(1, True), (0, False)])
async def test_earlier_message_counts_before_a_solution(coach, ago, independent):
    await coach.turn(FULL_EXPLANATION)
    shown = ("show_solution", {"kind": "code"})
    if ago:
        [_, result] = await coach.turn("Show me", tools=[shown, explain(ago=1)])
    else:
        await coach.turn("Show me", tools=[shown])
        [result] = await coach.turn(FULL_EXPLANATION, tools=[explain()])
    assert result["data"]["independent"] is independent


async def test_only_learner_messages_of_this_question(coach, reviewer, db, monkeypatch):
    coach = Coach(db, coach.agent, monkeypatch)
    [result] = await coach.turn("Hello", tools=[explain("approach", ago=5)])
    assert result["success"] is False
    assert (await coach.attempt()).explanation == {}

    agent = reviewer.agent
    session = agent.session.session
    second = slot(GROUP_ANAGRAMS, "Question 2")
    queue = [*session.metadata["review_queue"], second]
    session.metadata["review_queue"] = queue
    await db.update_session_metadata(session.id, {"review_queue": queue})
    reviewer = Coach(db, agent, monkeypatch)
    await reviewer.turn(FULL_EXPLANATION)
    await db.update_session_focus(session.id, current_quest=GROUP_ANAGRAMS)
    await agent.resume_session(session.id)
    [result] = await reviewer.turn("Next one", tools=[explain(ago=1)])
    assert result["success"] is False
    assert (await reviewer.attempt()).explanation == {}


async def test_message_about_another_problem_is_refused(coach):
    await coach.turn("two sum uses a hashmap")
    await coach.turn("group anagrams please", tools=[switch_to(GROUP_ANAGRAMS)])
    await coach.turn("the cost is n k log k")
    await coach.turn("back to two sum", tools=[switch_to(TWO_SUM)])
    [refused] = await coach.turn("ok", tools=[explain("complexity", ago=2)])
    assert refused["success"] is False
    assert "not an answer to this question" in refused["error"]
    [accepted] = await coach.turn("go on", tools=[explain("approach", ago=5)])
    assert accepted["success"], accepted
    assert list((await coach.attempt()).explanation) == ["approach"]


async def test_message_from_before_the_last_finish_is_refused(coach):
    await coach.turn(FULL_EXPLANATION, tools=[explain()])
    assert (await coach.finish()).credit == "explained"
    [result] = await coach.turn("Again", tools=[explain(ago=1)])
    assert result["success"] is False
    assert (await coach.attempt()).explanation == {}


async def test_first_message_counts_before_the_attempt_exists(coach, db):
    await coach.turn("I use a hashmap")
    assert await db.get_attempts("default", TWO_SUM) == []
    [result] = await coach.turn("Hm", tools=[explain("approach", ago=1)])
    assert result["success"], result


async def test_refused_message_writes_nothing(coach, reviewer, db, monkeypatch):
    coach = Coach(db, coach.agent, monkeypatch)
    [result] = await coach.turn("Hello", tools=[explain("approach", ago=4)])
    assert result["success"] is False
    assert await db.get_attempts("default", TWO_SUM) == []

    reviewer = Coach(db, reviewer.agent, monkeypatch)
    await reviewer.turn("Teach me", tools=[("start_relearning", {})])
    session_id = reviewer.agent.session.session.id
    [before] = (await db.get_session(session_id)).metadata["review_queue"]
    [result] = await reviewer.turn("Ok", tools=[explain("approach", ago=5)])
    assert result["success"] is False
    [after] = (await db.get_session(session_id)).metadata["review_queue"]
    assert after == before and "explained" not in after


async def test_peek_never_creates_an_attempt(coach, reviewer, db):
    for one in (coach, reviewer):
        session = await db.get_session(one.agent.session.session.id)
        assert await peek_attempt(db, session) is None
        assert await db.get_attempts("default", TWO_SUM) == []
    attempt = await coach.attempt()
    session = await db.get_session(coach.agent.session.session.id)
    assert (await peek_attempt(db, session)).id == attempt.id


async def test_only_the_newest_messages_stay_bound(coach, db):
    for i in range(25):
        await coach.agent.session.add_user_message(f"m{i}", turn_id=f"turn-{i}")
    session = await db.get_session(coach.agent.session.session.id)
    turns = session.metadata["practice_turns"]
    assert list(turns) == [f"turn-{i}" for i in range(5, 25)]
    assert turns["turn-24"] == {"key": TWO_SUM}


@pytest.mark.parametrize("who", ["coach", "reviewer"])
async def test_the_coach_result_carries_the_card(coach, reviewer, db, monkeypatch, who):
    one = Coach(db, {"coach": coach, "reviewer": reviewer}[who].agent, monkeypatch)
    await prove(db, session_id=one.agent.session.session.id)
    call: tuple[str, dict] = ("complete_quest", {})
    if who == "reviewer":
        call = ("record_review", {"quest_id": TWO_SUM, "success": True})
    one.script = [
        LLMResponse(
            content="", tool_calls=[ToolCall(id="t", name=call[0], arguments=call[1])]
        ),
        LLMResponse(content="Ok."),
    ]
    events = [e async for e in one.agent.run_stream("Done")]
    [rep] = [
        e.data["rep_logged"]
        for e in events
        if e.type == "state_updated" and "rep_logged" in e.data
    ]
    assert rep["card"]["headline"] == "You solved Two Sum on your own!"


# ==================== The coach suggests a miss ====================


def stuck_on(reason: str):
    return ("suggest_miss", {"reason": reason})


async def _everything(db) -> tuple:
    return (
        await db.get_attempts("default", TWO_SUM),
        await db.get_practice_events("default"),
        await db.get_completed_quests("default"),
    )


@pytest.mark.parametrize("who", ["coach", "reviewer"])
async def test_a_suggested_miss_changes_nothing(who, coach, reviewer, db, monkeypatch):
    scripted = {"coach": coach, "reviewer": reviewer}[who]
    fixture = Coach(db, scripted.agent, monkeypatch)
    calls = [
        ToolCall(id=f"t{i}", name="suggest_miss", arguments={"reason": reason})
        for i, reason in enumerate(("why", "edge_cases"))
    ]
    fixture.script = [
        LLMResponse(content="", tool_calls=calls),
        LLMResponse(content="Shall we come back to it tomorrow?"),
    ]
    events = [e async for e in fixture.agent.run_stream("I am stuck")]
    [prompt] = [
        e.data["miss_suggested"]
        for e in events
        if e.type == "state_updated" and "miss_suggested" in e.data
    ]
    # The learner was stuck from the start: nothing was recorded or opened before.
    [attempt], events, completed = await _everything(db)
    assert prompt == {"label": "the edge cases", "attempt_id": attempt.id}
    assert attempt.status == "open" and not attempt.explanation
    assert (events, completed) == ([], [])
    assert (await fixture.attempt()).id == attempt.id


async def test_only_practice_and_reviews_can_suggest_a_miss(coach, db):
    allowed = set()
    for mode in SessionMode:
        if mode != SessionMode.SIMULATING:
            await coach.agent.set_mode(mode, quest_id=TWO_SUM)
            if "suggest_miss" in {t["name"] for t in coach.agent.get_tools_for_llm()}:
                allowed.add(mode)
    assert allowed == {SessionMode.PRACTICING, SessionMode.REVIEWING}
    coach.agent.session.session.metadata["mock_started_at"] = "2026-03-01T09:00:00"
    assert coach.agent.get_tools_for_llm() == []


async def test_a_lesson_cannot_suggest_a_miss(reviewer):
    reviewer.agent.workflow.state.mode = SessionMode.REVIEWING
    await reviewer.turn("Hello")
    assert "suggest_miss" in reviewer.offered
    await reviewer.turn("Teach me", tools=[("start_relearning", {})])
    assert "suggest_miss" not in reviewer.offered


async def test_a_suggested_miss_needs_a_known_reason_and_open_work(coach, db):
    session_id = coach.agent.session.session.id

    async def suggest(reason: str):
        return await ToolRegistry().execute(
            "suggest_miss",
            db=db,
            user_id="default",
            session_id=session_id,
            reason=reason,
        )

    await db.update_session_focus(session_id, current_quest=None)
    result = await suggest("why")
    assert result.success is False and "No problem is open" in str(result.error)
    await db.update_session_focus(session_id, current_quest=TWO_SUM)
    await prove(db, session_id=session_id)
    assert (await suggest("laziness")).success is False
    assert (await suggest("why")).success is True
    await coach.finish()
    await coach.attempt()  # the editor opens the next attempt
    result = await suggest("why")
    assert result.success is False and "already finished" in str(result.error)


async def test_a_message_about_one_problem_is_no_proof_for_the_next(coach, db):
    """The coach opens the next problem and records in the same turn."""
    anagrams = "arrays_hashing_group_anagrams"
    [_, result] = await coach.turn(
        FULL_EXPLANATION + " Next: group anagrams please",
        tools=[("start_quest", {"quest_id": anagrams}), explain()],
    )
    assert result["success"] is False and "not an answer" in result["error"]
    assert not any(a.explanation for a in await db.get_attempts("default", anagrams))
    [result] = await coach.turn("Sorted letters are the key", tools=[explain("why")])
    assert result["success"], result


async def test_the_first_message_can_open_and_explain_a_problem(
    db, tmp_path, monkeypatch
):
    agent = SDKCoachAgent(db=db, solutions_dir=tmp_path / "solutions")
    await agent.initialize()
    [_, result] = await Coach(db, agent, monkeypatch).turn(
        "Let's do Two Sum. " + FULL_EXPLANATION,
        tools=[("start_quest", {"quest_id": TWO_SUM}), explain()],
    )
    assert result["success"], result


@pytest.mark.parametrize("args", [{}, {"success": True}])
async def test_the_coach_saves_a_review_without_naming_the_default(reviewer, db, args):
    """The model leaves out ``success`` because true is its default."""
    await reviewer.turn(FULL_EXPLANATION, tools=[explain()])
    [result] = await reviewer.turn(
        "done", tools=[("record_review", {"quest_id": TWO_SUM, **args})]
    )
    assert result["success"], result
    assert result["data"]["status"] == "recorded"
    [event] = await db.get_practice_events()
    assert event.success


async def test_the_default_does_not_save_an_empty_review(reviewer, db):
    [result] = await reviewer.turn(
        "done", tools=[("record_review", {"quest_id": TWO_SUM})]
    )
    assert result["data"]["status"] == "nothing"
    [refused] = await reviewer.turn(
        "I missed it",
        tools=[("record_review", {"quest_id": TWO_SUM, "success": False})],
    )
    assert refused["success"] is False
    assert await db.get_practice_events() == []


def test_prompts_ask_for_a_check_before_a_record():
    core = (Path("dsa_coach/ai/skills") / "core.md").read_text()
    assert "Test a part before you record it" in core
    assert "do not record that part" in core
    assert "A missing detail is not a wrong step" in core
    tool = ToolRegistry().get_tool("record_explanation")
    assert "every valid input" in tool.description
    assert "both time and space" in tool.description


def test_prompts_ask_for_one_efficient_solution():
    core = (Path("dsa_coach/ai/skills") / "core.md").read_text()
    tool = ToolRegistry().get_tool("record_explanation").description
    assert "The approach must be efficient" in core
    assert "All parts belong to one solution" in core
    for text in (core, tool):
        assert "brute force" in text
        assert "need not be the fastest" in text  # O(n log n) is enough
        assert "all subsets" in text  # exhaustive search can be the best answer
        assert "same subproblem" in text  # exponential recursion is a brute force
        assert "also in a later message" in text


def test_the_coach_has_no_hint_tool():
    """No problem has stored hints, so the tool always failed."""
    assert ToolRegistry().get_tool("get_hint") is None
    assert not any("get_hint" in names for names in TOOL_AVAILABILITY.values())
