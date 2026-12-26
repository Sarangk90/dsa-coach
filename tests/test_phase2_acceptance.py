"""The acceptance scenarios of Phase 2, told as a learner's days."""

import json
import re

import pytest

from dsa_coach.agent.sdk_agent import AgentStreamEvent, SDKCoachAgent
from dsa_coach.agent.workflows import SessionMode
from dsa_coach.ai.client import LLMResponse, StreamChunk, ToolCall
from dsa_coach.curriculum import load_all_problems
from dsa_coach.domain import credit
from dsa_coach.services.dashboard_service import get_dashboard_summary
from dsa_coach.storage.db import Database
from tests.attempt_helpers import SOLUTION, TWO_SUM, Learner, solved_before

ANAGRAMS = "arrays_hashing_group_anagrams"
TITLES = {p["problem_id"]: p["problem_name"] for p in load_all_problems()}


@pytest.fixture(autouse=True)
def released(monkeypatch):
    monkeypatch.setattr(credit, "EXPLAINED_RELEASED", True)


@pytest.fixture
async def db(tmp_path):
    async with Database(tmp_path / "coach.db") as database:
        yield database


@pytest.fixture
def learner(db):
    return Learner(db)


@pytest.fixture
def script(monkeypatch):
    """The tool calls of the next coach answer, and the prompts that it saw."""
    calls: list[tuple[str, dict]] = []
    prompts: list[str] = []

    async def stream(**kwargs):
        prompts.append(str(kwargs["system_prompt"]))
        tools = [
            ToolCall(id=f"t{i}", name=name, arguments=args)
            for i, (name, args) in enumerate(calls)
        ]
        calls.clear()
        response = LLMResponse(content="" if tools else "Ok.", tool_calls=tools)
        yield StreamChunk(type="response_complete", response=response)

    monkeypatch.setattr("dsa_coach.ai.client.stream_ai_response_with_tools", stream)
    return calls, prompts


async def practise(db, tmp_path) -> SDKCoachAgent:
    agent = SDKCoachAgent(db=db, solutions_dir=tmp_path / "solutions")
    await agent.initialize()
    await agent.set_mode(
        SessionMode.PRACTICING, pattern_id="arrays_hashing", quest_id=TWO_SUM
    )
    return agent


async def say(agent, script, text: str, *tools) -> list[AgentStreamEvent]:
    """Send a message. Return the events."""
    script[0].extend(tools)
    events = [e async for e in agent.run_stream(text)]
    assert not [e for e in events if e.type == "error"], events
    assert all(e.data["success"] for e in events if e.type == "tool_result"), events
    return events


def record(*points: str, ago: int = 0):
    args: dict = {"points": list(points)}
    return ("record_explanation", args | ({"messages_ago": ago} if ago else {}))


async def test_9_return_after_a_long_break(learner):
    await learner.run()
    await learner.finish()
    learner.day(60)
    await learner.points()
    card = (await learner.finish()).card
    text = json.dumps(card)
    assert card["note"] == "Good to see you again."
    assert "59" not in text and "60" not in text
    assert not re.search(r"days (ago|away)|been \d+", text)


async def test_12_dictation_over_three_messages(db, tmp_path, script):
    agent = await practise(db, tmp_path)
    await say(agent, script, "a hashmap of what i saw", record("approach"))
    await say(
        agent,
        script,
        "the partner is already in there so one pass is enough",
        record("why"),
    )
    last = "same number twice is fine i check first o of n time o of n space"
    tools = [record("edge_cases", "complexity"), record("approach")]
    events = await say(agent, script, last, *tools)
    accepted = [e.data["data"]["accepted"] for e in events if e.type == "tool_result"]
    assert accepted[-1] == list(credit.POINTS)
    events = await say(agent, script, "done", ("complete_quest", {}))
    [result] = [e.data for e in events if e.type == "tool_result"]
    assert result["data"]["card"]["headline"] == "You understood Two Sum!"
    assert len(await db.get_practice_events()) == 1


async def test_the_hashmap_conversation_of_the_design(db, tmp_path, script):
    agent = await practise(db, tmp_path)
    await say(agent, script, "I'll use a hashmap to store previously seen numbers.")
    await say(
        agent,
        script,
        "Because I can check for the complement in constant average time.",
        record("why"),
        record("approach", ago=1),
    )
    await say(agent, script, "What do you want to know next?")
    context = script[1][-1]
    line = next(
        row
        for row in context.splitlines()
        if "edge_cases" in row and "open" in row.lower()
    )
    still_open = line.lower().split("open")[-1]
    assert "edge_cases" in still_open and "complexity" in still_open
    assert "approach" not in still_open and "why" not in still_open


async def test_learned_with_the_coach_then_alone(db, learner):
    await learner.show("algorithm")
    await learner.run()
    first = await learner.finish()
    assert (first.credit, first.card["note"]) == ("learning", "")
    assert first.card["headline"] == "You learned a new approach!"
    learner.day(2)
    await learner.run()
    second = await learner.finish()
    assert second.card["note"] == (
        "Last time you used a solution. This time you did it alone."
    )
    assert (await get_dashboard_summary(db))["stats"]["alone_after_help"] == 1


async def test_a_suggested_miss_changes_nothing(db, tmp_path, script):
    agent = await practise(db, tmp_path)
    await say(agent, script, "a hashmap?", record("approach"))
    events = await say(
        agent, script, "I am stuck", ("suggest_miss", {"reason": "code"})
    )
    assert any(e.data.get("miss_suggested") for e in events)
    assert await db.get_practice_events() == []
    learner = Learner(db)
    [learner.attempt] = await db.get_attempts("default", TWO_SUM)
    learner.now = learner.attempt.started_at
    await learner.points()
    await learner.run()
    assert (await learner.finish()).credit == "both"
    assert [e.success for e in await db.get_practice_events()] == [True]


async def test_a_new_learner_gets_two_sum_everywhere(db, tmp_path, script):
    home = (await get_dashboard_summary(db))["next_up"]
    assert (home["quest_id"], home["title"]) == (TWO_SUM, "Two Sum")
    agent = SDKCoachAgent(db=db, solutions_dir=tmp_path / "solutions")
    await agent.initialize()
    await say(agent, script, "Start", ("start_quest", {}))
    assert agent.session.session.current_quest == TWO_SUM


async def test_each_explanation_belongs_to_its_own_problem(db, tmp_path, script):
    agent = await practise(db, tmp_path)
    await say(agent, script, "Two Sum needs a hashmap", record("approach"))
    await say(agent, script, "Next", ("start_quest", {"quest_id": ANAGRAMS}))
    await say(agent, script, "Sorted letters are the key", record("approach"))
    await say(agent, script, "Back", ("start_quest", {"quest_id": TWO_SUM}))
    script[0].append(record("why", ago=2))  # that message is about Group Anagrams
    events = [e async for e in agent.run_stream("And now?")]
    messages = await db.get_messages(agent.session.session.id)
    said = {m.turn_id: m.content for m in messages if m.role == "user"}
    for quest, word in ((TWO_SUM, "Two Sum"), (ANAGRAMS, "letters")):
        for attempt in await db.get_attempts("default", quest):
            for point in attempt.explanation.values():
                assert word in said[point["message_id"]], (quest, events)
    [two_sum] = await db.get_attempts("default", TWO_SUM)
    assert "approach" in two_sum.explanation


UNDERSTOOD = re.compile(r"underst|explained it|explained why|handled the|identified")


async def test_label_off_claims_no_understanding(db, tmp_path, script, monkeypatch):
    monkeypatch.setattr(credit, "EXPLAINED_RELEASED", False)
    await solved_before(db, ANAGRAMS)
    learner = Learner(db)
    await learner.points()
    explained = await learner.finish()
    learner.day(2)
    await learner.run(code=SOLUTION)
    coded = await learner.finish()
    assert (explained.state, coded.state) == ("learning", "coded")
    for result in (explained, coded):
        assert not UNDERSTOOD.search(json.dumps(result.card).lower()), result.card
    summary = await get_dashboard_summary(db)
    assert summary["stats"]["explained_count"] is None
    assert '"explained"' not in json.dumps(summary)
