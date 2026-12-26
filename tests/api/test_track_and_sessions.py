"""The track, silent practice and the welcome after a break."""

import re
from datetime import datetime, timedelta

import pytest

from dsa_coach.ai.client import LLMResponse, StreamChunk, ToolCall
from dsa_coach.ai.student_context import build_student_context
from dsa_coach.curriculum import load_all_problems
from tests.attempt_helpers import DRAFT, TWO_SUM, solved_before

NEETCODE = "neetcode_150"
ROTATE = "arrays_hashing_rotate_image"


@pytest.fixture
def coach_tools(monkeypatch):
    """Let the coach call the given tools in its next answer."""
    calls: list[tuple[str, dict]] = []

    async def stream(**kwargs):
        tools = [
            ToolCall(id=f"t{i}", name=name, arguments=args)
            for i, (name, args) in enumerate(calls)
        ]
        calls.clear()
        response = LLMResponse(content="" if tools else "Ok.", tool_calls=tools)
        yield StreamChunk(type="response_complete", response=response)

    monkeypatch.setattr("dsa_coach.ai.client.stream_ai_response_with_tools", stream)
    return calls


async def _session(c, **body) -> str:
    return (await c.post("sessions", json=body)).json()["id"]


async def _say(c, sid, source) -> None:
    r = await c.post(f"sessions/{sid}/chat", json={"message": "Go", "source": source})
    assert "event: error" not in r.text, r.text


async def _quest(c, sid) -> str:
    return (await c.get(f"sessions/{sid}")).json()["current_quest"]


@pytest.mark.parametrize("created_with", ["fast_track", NEETCODE])
async def test_home_and_chat_use_the_selected_track(studio, coach_tools, created_with):
    c, db = studio
    await db.conn.execute("DELETE FROM quest_completions")
    await db.conn.commit()
    home = (await c.get("dashboard", params={"source": NEETCODE})).json()["next_up"]
    sid = await _session(c, source=created_with)
    coach_tools.append(("start_quest", {}))
    await _say(c, sid, NEETCODE)
    assert await _quest(c, sid) == home["quest_id"]


async def test_a_track_from_the_coach_stays_until_the_selector_moves(
    studio, coach_tools
):
    c, db = studio

    async def track(sid) -> str:
        session = await db.get_session(sid)
        return session.metadata["active_curriculum_mode"]

    sid = await _session(c, source="fast_track")
    coach_tools.append(("set_curriculum_mode", {"mode": NEETCODE}))
    await _say(c, sid, "fast_track")
    assert await track(sid) == NEETCODE
    await _say(c, sid, "fast_track")
    assert await track(sid) == NEETCODE
    await _say(c, sid, "all")
    assert await track(sid) == "fast_track"


async def test_practice_without_a_message_is_kept(studio):
    c, _ = studio
    worked = await _session(c, mode="practicing", quest_id=ROTATE)
    empty = await _session(c, mode="practicing", quest_id=TWO_SUM)
    for sid, quest in ((worked, ROTATE), (empty, TWO_SUM)):
        body = {"quest_id": quest, "session_id": sid}
        attempt = (await c.post("attempts", json=body)).json()
        if sid == worked:
            run = {"code": DRAFT, "attempt_id": attempt["id"]}
            await c.post(f"solutions/{quest}/run", json=run)
    listed = await c.get("sessions", params={"include_empty": False})
    [row] = listed.json()["sessions"]
    assert (row["id"], row["display_title"]) == (worked, "Rotate Image")
    home = await _session(c)
    briefing = (await c.get(f"sessions/{home}/briefing")).json()
    assert "partway through **Rotate Image**" in briefing["opening_message"]


async def test_nobody_counts_the_missed_days(studio):
    c, db = studio
    await db.conn.execute("DELETE FROM quest_completions")
    await solved_before(db, TWO_SUM, at=datetime.now() - timedelta(days=40))
    sid = await _session(c)
    briefing = (await c.get(f"sessions/{sid}/briefing")).json()
    context = await build_student_context(db, "default")
    assert "Welcome back" in briefing["opening_message"]
    assert "welcome them back" in context
    for text in (briefing["opening_message"], briefing["greeting"], context):
        assert not re.search(r"\b(3[89]|4[01]) ?d", text), text


@pytest.mark.parametrize("days", [1, 2, 3])
async def test_the_opening_does_not_count_a_short_break(studio, days):
    c, db = studio
    await db.conn.execute("DELETE FROM quest_completions")
    await db.conn.execute("DELETE FROM practice_events")
    await solved_before(db, TWO_SUM, at=datetime.now() - timedelta(days=days))
    sid = await _session(c)
    opening = (await c.get(f"sessions/{sid}/briefing")).json()["opening_message"]
    word = "Yesterday" if days == 1 else "Recently"
    assert f"{word} we worked on **Two Sum**" in opening
    assert "days ago" not in opening


async def test_all_tracks_go_on_after_fast_track(studio, coach_tools):
    c, db = studio
    solved = [p["problem_id"] for p in load_all_problems("fast_track")]
    await solved_before(db, *solved, at=datetime.now())
    home = (await c.get("dashboard", params={"source": "all"})).json()["next_up"]
    assert home["kind"] == "practice" and home["quest_id"] not in solved
    sid = await _session(c, source="all")
    coach_tools.append(("start_quest", {}))
    await _say(c, sid, "all")
    assert await _quest(c, sid) == home["quest_id"]
