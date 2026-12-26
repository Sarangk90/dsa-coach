from datetime import datetime, timedelta

import httpx
import pytest

from dsa_coach.api.app import create_app
from dsa_coach.services.practice import review
from dsa_coach.storage.models import QuestCompletion
from dsa_coach.tools.progress_review import record_review
from tests.attempt_helpers import prove


@pytest.fixture
async def studio(tmp_path):
    app = create_app(
        db_path=tmp_path / "practice.db",
        solutions_dir=tmp_path / "solutions",
        csrf_token="tok",
        allow_test_host=True,
    )
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://127.0.0.1:8000/api/",
            headers={"X-Coach-Token": "tok"},
        ) as c,
    ):
        db = app.state.coach.db
        old = datetime.now() - timedelta(days=2)
        for q in [
            "arrays_hashing_two_sum",
            "arrays_hashing_group_anagrams",
            "design_lru_cache",
        ]:
            await db.upsert_quest_completion(
                QuestCompletion(
                    id=q,
                    quest_id=q,
                    pattern_id=q.rsplit("_", 1)[0],
                    completed_at=old,
                    last_reviewed=old,
                    next_review_in=1,
                )
            )
        yield c, db


@pytest.mark.asyncio
@pytest.mark.parametrize("agent_first", [True, False])
async def test_manual_and_chat_share_receipt_and_checkpoint(studio, agent_first):
    c, db = studio
    sid = (await c.post("sessions", json={})).json()["id"]
    path = "sessions/" + sid
    before = db.conn.total_changes
    b = (await c.get(path + "/briefing")).json()
    assert before == db.conn.total_changes
    refs = [x["quest_id"] for x in b["review_plan"]["items"]]
    assert len(refs) >= 2
    launch = {"mode": "reviewing", "launch": "full", "presented_refs": refs}
    s = (await c.patch(path + "/mode", json=launch)).json()
    assert (await c.post("sessions", json=launch)).json()["id"] == sid
    key = s["current_quest"]
    q = (await db.get_session(sid)).current_quest
    assert q not in str(s)
    data = {"quest_id": key, "session_id": sid, "success": True}

    async def manual():
        res = await c.post(
            "progress/review", json=data, headers={"Idempotency-Key": key}
        )
        assert res.status_code == 200, res.text
        return res.json()

    async def tool():
        res = await record_review(db, q, session_id=sid)
        assert res.success
        return res.data

    await prove(db, session_id=sid)
    first, second = (tool, manual) if agent_first else (manual, tool)
    result = await first()
    again = await second()
    assert again["next_review_date"] == result["next_review_date"]
    assert again["credit"] == result["credit"] == "coded"
    assert (
        await c.post("progress/review", json={**data, "success": False})
    ).status_code == 409
    assert (await c.post(path + "/warmup", json={"action": "pause"})).json()[
        "metadata"
    ]["warmup_state"] == "paused"
    assert (await c.get(path + "/briefing")).json()["resume_target"]["id"] == sid
    await c.post(path + "/warmup", json={"action": "resume"})
    new = (await c.post(path + "/warmup", json={"action": "next", "key": key})).json()
    assert new["current_quest"] != key
    await manual()
    events = await db.get_practice_events("default")
    assert len(events) == 1 and events[0].was_blind
    await c.post(path + "/warmup", json={"action": "finish"})
    assert (await c.get(path + "/briefing?source=all")).json()["warmup_closed"]
    assert not (await c.get("dashboard")).json()["review_batch"]["today"]


@pytest.mark.asyncio
async def test_rollback_and_retry(studio, monkeypatch):
    c, db = studio
    s = (await c.post("sessions", json={"mode": "reviewing", "launch": "one"})).json()
    sid = s["id"]
    await prove(db, session_id=sid)
    with monkeypatch.context() as m:

        async def fail(*args):
            raise RuntimeError("interrupted")

        m.setattr(db, "update_session_metadata", fail)
        with pytest.raises(RuntimeError):
            await review(
                db,
                "default",
                s["current_quest"],
                session_id=sid,
                success=True,
                hints_used=0,
                next_review_in_days=None,
            )
    assert not await db.get_practice_events("default")
    assert not await db.get_pattern_recognition_stats("default")
    assert (
        await c.post(
            "progress/review", json={"quest_id": s["current_quest"], "session_id": sid}
        )
    ).status_code == 200
    assert (await c.get("dashboard")).json()["warmup_closed"]


@pytest.mark.asyncio
async def test_mock_freezes_and_masks(studio):
    c, db = studio
    s = (await c.post("sessions", json={"mode": "simulating"})).json()
    sid = s["id"]
    path = "sessions/" + sid
    q = (await db.get_session(sid)).current_quest
    assert q not in str(s)
    sol = "solutions/" + s["current_quest"]
    res = (await c.get(sol, params={"session_id": sid})).json()
    assert res["problem_summary"] and res["content"] == res["starter_code"]
    assert q not in str(res)
    assert (
        await c.put(sol, json={"content": "test", "session_id": sid})
    ).status_code == 409
    assert (
        await c.patch(path + "/mode", json={"mode": "practicing"})
    ).status_code == 409
    await c.post(path + "/warmup", json={"action": "assist"})
    a = (await c.post(path + "/mock/finish", json={})).json()["metadata"]
    assert a["assisted"] and a["debrief"]["signal"] == "Insufficient evidence"
    assert a == (await c.post(path + "/mock/finish", json={})).json()["metadata"]


@pytest.mark.asyncio
async def test_missing_starter_recovered_without_writing_over_solution(
    studio, tmp_path
):
    c, _ = studio
    path = "solutions/design_lru_cache"
    await c.get(path)
    file = next((tmp_path / "solutions").rglob("design_lru_cache.py"))
    old = '"""LRU Cache"""\n# Your code here\n'
    file.write_text(old)
    assert "class LRUCache" in (await c.get(path)).json()["content"]
    assert file.read_text() == old
    file.write_text("print(42)\n# Your code here")
    assert "class LRUCache" not in (await c.get(path)).json()["content"]


@pytest.mark.asyncio
async def test_revealed_review_restores_only_validated_trace(studio):
    c, db = studio
    session = (
        await c.post("sessions", json={"mode": "reviewing", "launch": "one"})
    ).json()
    sid = session["id"]
    path = "sessions/" + sid
    await db.add_message(
        sid,
        "tool_call",
        "private",
        tool_name="show_visual_trace",
        tool_args={
            "kind": "array",
            "title": "Example",
            "steps": [{"label": "Inspect", "explanation": "Compare", "values": [1, 2]}],
            "internal": "private",
        },
        tool_use_id="viz",
        turn_id="trace-turn",
    )
    assert not (await c.get(path + "/messages")).json()["visual_traces"]
    await c.post(path + "/warmup", json={"action": "reveal"})
    assert not (await c.get(path + "/messages")).json()["visual_traces"]
    await db.update_session_metadata(
        sid,
        {
            "practice_turns": {
                "trace-turn": {"key": session["current_quest"], "allowed": True}
            }
        },
    )
    await c.post(path + "/warmup", json={"action": "finish"})
    result = (await c.get(path + "/messages")).json()
    assert result["visual_traces"][0]["turn_id"] == "trace-turn"
    assert result["visual_traces"][0]["trace"]["title"] == "Example"
    assert "private" not in str(result)
    assert not result["messages"]


@pytest.mark.asyncio
async def test_relearn_same_turn_then_next_blind(studio, monkeypatch):
    from dsa_coach.ai.client import LLMResponse, StreamChunk, ToolCall

    c, db = studio
    s = (await c.post("sessions", json={"mode": "reviewing", "launch": "full"})).json()
    sid = s["id"]
    key = s["current_quest"]
    path = "sessions/" + sid
    calls = []
    prompts = []
    histories = []
    configs = []

    async def stream(**kwargs):
        prompts.append(str(kwargs["system_prompt"]))
        histories.append(str(kwargs["messages"]))
        configs.append(kwargs["config"])
        tools = {t["name"] for t in kwargs["tools"]}
        calls.append(tools)
        step = len(calls)
        args = {}
        if step == 1:
            name = "start_relearning"
        elif step == 2:
            name = "show_visual_trace"
            args = {
                "kind": "array",
                "title": "My visual",
                "steps": [{"label": "Read", "explanation": "Inspect", "values": [1]}],
            }
        elif step == 4:
            name = "acknowledge_explanation"
        else:
            text = "Try this.\n```dsviz\nsecret-diagram\n```"
            yield StreamChunk(type="text_delta", text=text[:12])
            yield StreamChunk(type="text_delta", text=text[12:])
            yield StreamChunk(
                type="response_complete", response=LLMResponse(content=text)
            )
            return
        yield StreamChunk(
            type="response_complete",
            response=LLMResponse(
                content="",
                tool_calls=[ToolCall(id=str(step), name=name, arguments=args)],
            ),
        )

    monkeypatch.setattr("dsa_coach.ai.client.stream_ai_response_with_tools", stream)
    response = await c.post(
        path + "/chat",
        json={
            "message": "Could we rebuild this from the basics?",
            "turn_id": "lesson",
            "attempt_key": key,
        },
    )
    assert "event: visual_trace" in response.text, response.text
    assert 'skill name="relearning"' not in prompts[0]
    assert 'skill name="relearning"' in prompts[1]
    assert 'skill name="guided_practice"' not in prompts[1]
    assert "Teach visually." not in prompts[1]
    assert "BLIND MODE ACTIVE" not in prompts[1]
    assert calls[1].isdisjoint({"get_hint", "review_code", "record_learning"})
    from dsa_coach.ai.client import teaching_config

    assert configs[1] == teaching_config(configs[0])
    assert "start_relearning" in calls[0] and "show_visual_trace" not in calls[0]
    assert "show_visual_trace" in calls[1] and "record_review" not in calls[1]
    assert response.text.index('"activity": "relearning"') < response.text.index(
        "event: visual_trace"
    )
    await c.post(
        path + "/chat",
        json={
            "message": "I can explain it because the invariant holds after each step.",
            "turn_id": "check",
        },
    )
    lesson = (await c.get(path)).json()["metadata"]["review_queue"][0]
    assert (
        lesson["status"] == "pending"
        and lesson["hints"]
        and lesson["explained"] == "check"
    )
    choice = await c.post(
        path + "/chat", json={"message": "Build it from scratch", "attempt_key": key}
    )
    assert "event: error" not in choice.text
    assert (await c.get(path)).json()["metadata"]["review_queue"][0] == lesson
    assert not await db.get_practice_events("default")
    assert not await db.get_pattern_recognition_stats("default")
    assert (
        await c.post(
            "progress/review",
            json={"quest_id": key, "session_id": sid, "success": True},
        )
    ).status_code == 409
    new = (await c.post(path + "/warmup", json={"action": "skip", "key": key})).json()
    assert new["blind_mode"] and new["current_quest"] != key
    blind = await c.post(
        path + "/chat", json={"message": "I want a small hint", "turn_id": "blind"}
    )
    assert "secret-diagram" in histories[3] and "My visual" in histories[3]
    assert "I want a small hint" in histories[-1]
    for marker in (
        "secret-diagram",
        "My visual",
        "Build it from scratch",
        "start_relearning",
    ):
        assert marker not in histories[-1]
    assert "BLIND MODE ACTIVE" in prompts[-1]
    assert "secret-diagram" not in blind.text
    assert 'skill name="relearning"' not in prompts[-1]
    assert configs[-1] == configs[0]
    history = (await c.get(path + "/messages")).json()
    assert history["visual_traces"][0]["trace"]["title"] == "My visual"
    assert any(
        m["attempt_key"] == key and "secret-diagram" in m["content"]
        for m in history["messages"]
    )
    assert "secret-diagram" not in (await c.get(path + "/turns/blind")).text
    assert (
        await c.post(path + "/warmup", json={"action": "relearn", "key": key})
    ).status_code == 409


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "command,miss",
    [
        ("Teach me this again.", False),
        ("Can you teach me this again ?", False),
        ("Mark this as a miss and teach me again", True),
    ],
)
async def test_relearning_grade_and_pause(studio, monkeypatch, command, miss):
    from dsa_coach.ai.client import LLMResponse, StreamChunk

    c, db = studio

    async def stream(**kwargs):
        assert "BLIND MODE ACTIVE" not in str(kwargs["system_prompt"])
        assert 'skill name="relearning"' in str(kwargs["system_prompt"])
        yield StreamChunk(type="text_delta", text="Small example")
        yield StreamChunk(
            type="response_complete", response=LLMResponse(content="Small example")
        )

    monkeypatch.setattr("dsa_coach.ai.client.stream_ai_response_with_tools", stream)
    session = (
        await c.post("sessions", json={"mode": "reviewing", "launch": "one"})
    ).json()
    sid = session["id"]
    key = session["current_quest"]
    path = "sessions/" + sid
    if not miss:
        await c.post(path + "/warmup", json={"action": "pause"})
        assert (
            await c.post(
                "progress/review",
                json={"session_id": sid, "quest_id": key, "success": False},
            )
        ).status_code == 409
    body = {"message": command, "turn_id": "only"}
    response = await c.post(path + "/chat", json=body)
    assert "Small example" in response.text
    await c.post(path + "/chat", json=body)
    fresh = (await c.get(path)).json()
    item = fresh["metadata"]["review_queue"][0]
    assert not fresh["blind_mode"] and item["activity"] == "relearning"
    assert item["status"] == ("miss" if miss else "pending")
    assert fresh["metadata"]["warmup_state"] == ("done" if miss else "paused")
    assert "Solid for" not in str(item)
    assert len(await db.get_practice_events("default")) == int(miss)


@pytest.mark.asyncio
async def test_relearn_after_final_miss_keeps_file_and_schedule(studio):
    c, db = studio
    s = (
        await c.post(
            "sessions",
            json={
                "mode": "reviewing",
                "quest_id": "arrays_hashing_two_sum",
                "blind_mode": True,
            },
        )
    ).json()
    sid, key = s["id"], s["current_quest"]
    payload = {"session_id": sid, "quest_id": key, "success": False}
    first = await c.post("progress/review", json=payload)
    assert first.status_code == 200
    path = "sessions/" + sid
    learned = (
        await c.post(path + "/warmup", json={"action": "relearn", "key": key})
    ).json()
    assert learned["metadata"]["warmup_state"] == "done" and not learned["blind_mode"]
    script = {
        "session_id": sid,
        "code": "def two_sum(nums, target):\n    seen={}\n    for i,n in enumerate(nums):\n        if target-n in seen: return [seen[target-n],i]\n        seen[n]=i",
    }
    assert (
        await c.put(
            "solutions/" + key, json={"session_id": sid, "content": script["code"]}
        )
    ).status_code == 409
    scratch = await c.post(
        "solutions/" + key + "/run", json={**script, "scratch": True}
    )
    assert scratch.json()["passed"]
    assert not (await c.get(path)).json()["metadata"]["review_queue"][0].get("tested")
    run = await c.post("solutions/" + key + "/run", json=script)
    assert run.json()["passed"], run.text
    item = (await c.get(path)).json()["metadata"]["review_queue"][0]
    assert item["tested"] and item["status"] == "miss"
    assert item["next_review_date"] == first.json()["next_review_date"]
    assert len(await db.get_practice_events("default")) == 1


def test_blind_stream_releases_inline_code_and_filters_split_diagrams():
    from dsa_coach.api.routes_chat import _blind_chunk

    assert _blind_chunk("Compare `left` to `right` now.") == (
        "Compare `left` to `right` now.",
        "",
    )
    assert _blind_chunk("`nums[i]` stays ~constant.") == (
        "`nums[i]` stays ~constant.",
        "",
    )
    assert _blind_chunk("Start `") == ("Start ", "`")
    assert _blind_chunk("`left` moves") == ("`left` moves", "")
    for marker in ("```", "~~~"):
        for kind in ("dsviz", "mermaid"):
            text = f"Before {marker} {kind}\nprivate diagram\n{marker} after."
            for size in range(1, len(text) + 1):
                output = held = ""
                for i in range(0, len(text), size):
                    visible, held = _blind_chunk(held + text[i : i + size])
                    output += visible
                assert output == "Before Diagram hidden during blind practice. after."
                assert not held
            assert (
                "private"
                not in _blind_chunk(text.split("private")[0] + "private", final=True)[0]
            )


@pytest.mark.asyncio
async def test_paused_explicit_miss_notifies_and_keeps_teaching(studio, monkeypatch):
    from dsa_coach.ai.client import LLMResponse, StreamChunk

    c, db = studio

    async def stream(**kwargs):
        yield StreamChunk(
            type="response_complete", response=LLMResponse(content="Small example")
        )

    monkeypatch.setattr("dsa_coach.ai.client.stream_ai_response_with_tools", stream)
    s = (await c.post("sessions", json={"mode": "reviewing", "launch": "one"})).json()
    path = "sessions/" + s["id"]
    await c.post(path + "/warmup", json={"action": "pause"})
    response = await c.post(
        path + "/chat", json={"message": "Mark this as a miss and teach me"}
    )
    assert '"review_paused": true' in response.text
    item = (await c.get(path)).json()["metadata"]["review_queue"][0]
    assert item["status"] == "pending" and item["activity"] == "relearning"
    assert not await db.get_practice_events("default")


@pytest.mark.asyncio
async def test_explicit_reschedule_in_finished_lesson_preserves_miss(
    studio, monkeypatch
):
    from dsa_coach.ai.client import LLMResponse, StreamChunk, ToolCall

    c, db = studio
    s = (
        await c.post(
            "sessions",
            json={
                "mode": "reviewing",
                "quest_id": "arrays_hashing_two_sum",
                "blind_mode": True,
            },
        )
    ).json()
    sid, key = s["id"], s["current_quest"]
    await c.post(
        "progress/review", json={"quest_id": key, "session_id": sid, "success": False}
    )
    path = "sessions/" + sid
    await c.post(path + "/warmup", json={"action": "relearn", "key": key})
    calls = []

    async def stream(**kwargs):
        calls.append([t["name"] for t in kwargs["tools"]])
        tools = (
            [
                ToolCall(
                    id="move",
                    name="reschedule_review",
                    arguments={"quest_id": "Two Sum", "next_review_in_days": 3},
                )
            ]
            if len(calls) == 1
            else []
        )
        yield StreamChunk(
            type="response_complete",
            response=LLMResponse(
                content="Moved" if not tools else "", tool_calls=tools
            ),
        )

    monkeypatch.setattr("dsa_coach.ai.client.stream_ai_response_with_tools", stream)
    await c.post(path + "/chat", json={"message": "Quiz me again in 3 days"})
    assert "reschedule_review" in calls[0]
    item = (await c.get(path)).json()["metadata"]["review_queue"][0]
    assert (
        item["next_review_date"]
        == (datetime.now() + timedelta(days=3)).date().isoformat()
    )
    assert (
        item["status"] == "miss" and len(await db.get_practice_events("default")) == 1
    )


@pytest.mark.asyncio
async def test_queued_drill_is_bound_to_original_attempt(studio):
    c, db = studio
    session = (
        await c.post("sessions", json={"mode": "reviewing", "launch": "full"})
    ).json()
    path = "sessions/" + session["id"]
    key = session["current_quest"]
    payload = {
        "pattern_id": "arrays_hashing",
        "correct": True,
        "session_id": session["id"],
        "quest_id": key,
    }

    async def score(receipt, **overrides):
        return await c.post(
            "drill/record",
            json={**payload, **overrides},
            headers={"Idempotency-Key": receipt},
        )

    original = await score("first")
    assert original.status_code == 200
    assert (await score("second")).status_code == 409
    next_item = (
        await c.post(path + "/warmup", json={"key": key, "action": "skip"})
    ).json()
    assert next_item["current_quest"] != key
    assert (await score("first")).json() == original.json()
    assert (await score("first", correct=False)).status_code == 409
    assert (await score("late")).status_code == 409
    assert (await score("missing", quest_id=None)).status_code == 409
    assert (await c.get(path)).json()["metadata"]["review_queue"] == next_item[
        "metadata"
    ]["review_queue"]
    assert (await db.get_pattern_recognition_stats("default"))[
        "arrays_hashing"
    ].attempts == 1


@pytest.mark.asyncio
async def test_direct_sdk_replays_only_the_current_attempt_after_resume(
    studio, monkeypatch
):
    from dsa_coach.agent.sdk_agent import SDKCoachAgent
    from dsa_coach.ai.client import LLMResponse

    c, db = studio
    sid = (
        await c.post("sessions", json={"mode": "reviewing", "launch": "full"})
    ).json()["id"]
    await db.add_message(sid, "assistant", "unmapped lesson")
    history = []

    async def respond(**kwargs):
        history.append(str(kwargs["messages"]))
        return LLMResponse(content="first explanation")

    monkeypatch.setattr("dsa_coach.ai.client.get_ai_response_with_tools", respond)
    agent = SDKCoachAgent(db)
    await agent.resume_session(sid)
    await agent.run("first question")
    await agent.resume_session(sid)
    await agent.run("follow up")
    assert "first question" in history[1] and "first explanation" in history[1]
    assert "unmapped lesson" not in history[1]
    assert (await c.post(f"sessions/{sid}/warmup", json={"action": "skip"})).is_success
    await agent.resume_session(sid)
    await agent.run("second question")
    assert "second question" in history[2] and "first" not in history[2]
    assert "first explanation" in str(agent.session.messages)


@pytest.mark.asyncio
@pytest.mark.parametrize("drill_first", [True, False])
async def test_review_and_drill_share_one_recognition_result(studio, drill_first):
    c, db = studio
    session = (
        await c.post(
            "sessions",
            json={
                "mode": "reviewing",
                "quest_id": "arrays_hashing_two_sum",
                "blind_mode": True,
            },
        )
    ).json()
    attempt = {"quest_id": session["current_quest"], "session_id": session["id"]}
    drill = {**attempt, "pattern_id": "arrays_hashing", "correct": True}
    if drill_first:
        assert (await c.post("drill/record", json=drill)).is_success
    await prove(db, session_id=session["id"])
    assert (
        await c.post("progress/review", json={**attempt, "success": True})
    ).is_success
    assert (await c.post("drill/record", json=drill)).status_code == 409
    (event,) = await db.get_practice_events("default")
    assert event.was_blind and event.recognition_recorded == drill_first
    stats = await db.get_pattern_recognition_stats("default")
    assert sum(s.attempts for s in stats.values()) == int(drill_first)
