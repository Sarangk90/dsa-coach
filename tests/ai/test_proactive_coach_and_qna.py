"""TDD tests for Milestone B: proactive Coach opening, intent skill routing, and rep_logged SSE."""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

import pytest

from dsa_coach.agent.sdk_agent import SDKCoachAgent
from dsa_coach.agent.workflows import SessionMode
from dsa_coach.ai.client import LLMResponse, StreamChunk, ToolCall
from dsa_coach.ai.skill_router import select_skills
from dsa_coach.storage.db import Database
from dsa_coach.storage.models import QuestCompletion
from tests.attempt_helpers import prove


def test_skill_router_detects_quick_rep_and_mock_intent_from_user_message():
    """Natural phrasing activates sprint_15m or mock_interview without UI time-slot presets."""
    quick_skills = select_skills(
        mode=SessionMode.GREETING,
        user_message="I want a quick one before standup",
    )
    assert "sprint_15m" in quick_skills

    mock_skills = select_skills(
        mode=SessionMode.GREETING,
        user_message="Can you mock interview me right now?",
    )
    assert "mock_interview" in mock_skills


@pytest.mark.asyncio
async def test_proactive_opening_shows_titles_without_pattern_names_and_adapts(
    tmp_path: Path,
):
    """Proactive opening adapts to yesterday's work vs rusty gap and hides pattern labels."""
    now = datetime.now()
    # 1. Yesterday consolidation
    async with Database(tmp_path / "yesterday.db") as db:
        for qid, pid in (
            ("arrays_hashing_two_sum", "arrays_hashing"),
            ("sliding_window_minimum_window_substring", "sliding_window"),
        ):
            await db.upsert_quest_completion(
                QuestCompletion(
                    id=f"default_{qid}",
                    quest_id=qid,
                    pattern_id=pid,
                    completed_at=now - timedelta(days=1),
                    last_reviewed=now - timedelta(days=1),
                    next_review_in=1,
                )
            )
            await db.add_practice_event(
                "default",
                qid,
                pid,
                "solve",
                success=True,
                event_date=now - timedelta(days=1),
            )
        agent = SDKCoachAgent(db=db, allow_browser=False)
        await agent.initialize()
        briefing = await agent.get_daily_briefing()

        opening = briefing["opening_message"]
        assert "Two Sum" in opening
        assert "Minimum Window Substring" in opening
        assert "yesterday" in opening.lower()
        # Titles only — must NOT spoil pattern names
        assert "sliding window" not in opening.lower()
        assert "arrays & hashing" not in opening.lower()
        assert briefing["review_plan"]["mode"] == "yesterday"

    # 2. Long gap (90d rusty) -> pattern-grouped warm-up
    async with Database(tmp_path / "rusty.db") as db:
        for qid in (
            "sliding_window_minimum_window_substring",
            "sliding_window_longest_substring_without_repeating",
        ):
            await db.upsert_quest_completion(
                QuestCompletion(
                    id=f"default_{qid}",
                    quest_id=qid,
                    pattern_id="sliding_window",
                    completed_at=now - timedelta(days=90),
                    last_reviewed=now - timedelta(days=90),
                    next_review_in=1,
                    stability_days=2.0,
                    peak_stability_days=2.0,
                )
            )
        agent2 = SDKCoachAgent(db=db, allow_browser=False)
        await agent2.initialize()
        briefing2 = await agent2.get_daily_briefing()

        opening2 = briefing2["opening_message"]
        assert briefing2["review_plan"]["mode"] == "rusty_pattern"
        assert "Minimum Window Substring" in opening2
        assert "Longest Substring Without Repeating Characters" in opening2
        assert "rusty" in opening2.lower() or "warm" in opening2.lower()
        # Still hides the pattern name!
        assert "sliding window" not in opening2.lower()


@pytest.mark.asyncio
async def test_proactive_opening_seeded_as_turn_0_only_when_user_replies(
    tmp_path: Path, monkeypatch
):
    """Unused greeting sessions stay 0-message; once user replies, opening is persisted as Turn 0."""
    from httpx import ASGITransport, AsyncClient

    from dsa_coach.api.app import create_app

    seen_messages: list[list[dict]] = []

    async def _fake_stream(messages, system_prompt, tools, **kwargs):
        seen_messages.append(list(messages))
        yield StreamChunk(type="text_delta", text="Great, let's start with Two Sum.")
        yield StreamChunk(
            type="response_complete",
            response=LLMResponse(content="Great, let's start with Two Sum."),
        )

    monkeypatch.setattr(
        "dsa_coach.ai.client.stream_ai_response_with_tools", _fake_stream
    )

    app = create_app(
        db_path=tmp_path / "turn0.db",
        solutions_dir=tmp_path / "solutions",
        csrf_token="tok",
    )
    async with app.router.lifespan_context(app):
        # Seed one yesterday completion
        now = datetime.now()
        await app.state.coach.db.upsert_quest_completion(
            QuestCompletion(
                id="default_arrays_hashing_two_sum",
                quest_id="arrays_hashing_two_sum",
                pattern_id="arrays_hashing",
                completed_at=now - timedelta(days=1),
                last_reviewed=now - timedelta(days=1),
                next_review_in=1,
            )
        )
        await app.state.coach.db.add_practice_event(
            "default",
            "arrays_hashing_two_sum",
            "arrays_hashing",
            "solve",
            success=True,
            event_date=now - timedelta(days=1),
        )

        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://127.0.0.1") as ac:
            headers = {"X-Coach-Token": "tok", "Origin": "http://127.0.0.1"}
            sess = (
                await ac.post(
                    "/api/sessions", json={"mode": "greeting"}, headers=headers
                )
            ).json()
            sid = sess["id"]

            brief = (await ac.get(f"/api/sessions/{sid}/briefing")).json()
            assert "Two Sum" in brief["opening_message"]

            # Before replying, session has 0 messages (not a ghost session in include_empty=false)
            non_empty = (await ac.get("/api/sessions?include_empty=false")).json()[
                "sessions"
            ]
            assert all(s["id"] != sid for s in non_empty)

            # User replies naturally
            chat_resp = await ac.post(
                f"/api/sessions/{sid}/chat",
                json={"message": "Yes, let's review it"},
                headers=headers,
            )
            assert chat_resp.status_code == 200

            # LLM received the proactive opening as Turn 0 assistant context!
            assert len(seen_messages) == 1
            assert seen_messages[0][0]["role"] == "assistant"
            assert "Two Sum" in seen_messages[0][0]["content"]
            assert seen_messages[0][1]["role"] == "user"
            assert seen_messages[0][1]["content"] == "Yes, let's review it"


@pytest.mark.asyncio
@pytest.mark.parametrize("has_evidence", [True, False])
async def test_run_stream_emits_rep_logged_payload_on_record_review_tool(
    tmp_path: Path, monkeypatch, has_evidence
):
    """state_updated includes rep_logged only if the review was really saved."""
    now = datetime.now()
    call_count = 0

    async def _fake_stream(messages, system_prompt, tools, **kwargs):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            yield StreamChunk(
                type="response_complete",
                response=LLMResponse(
                    content="",
                    tool_calls=[
                        ToolCall(
                            id="tc_1",
                            name="record_review",
                            arguments={
                                "quest_id": "arrays_hashing_two_sum",
                                "success": True,
                            },
                        )
                    ],
                    stop_reason="tool_use",
                ),
            )
        else:
            yield StreamChunk(type="text_delta", text="Clean recall logged!")
            yield StreamChunk(
                type="response_complete",
                response=LLMResponse(content="Clean recall logged!"),
            )

    monkeypatch.setattr(
        "dsa_coach.ai.client.stream_ai_response_with_tools", _fake_stream
    )

    async with Database(tmp_path / "rep_logged.db") as db:
        await db.upsert_quest_completion(
            QuestCompletion(
                id="default_arrays_hashing_two_sum",
                quest_id="arrays_hashing_two_sum",
                pattern_id="arrays_hashing",
                completed_at=now - timedelta(days=3),
                last_reviewed=now - timedelta(days=3),
                next_review_in=1,
            )
        )
        if has_evidence:
            await prove(db)
        agent = SDKCoachAgent(db=db, allow_browser=False)
        await agent.initialize()
        await agent.set_mode(
            SessionMode.REVIEWING,
            pattern_id="arrays_hashing",
            quest_id="arrays_hashing_two_sum",
            blind_mode=True,
        )

        state_events = []
        async for ev in agent.run_stream("Hash map value->index, O(n) time and space."):
            if ev.type == "state_updated":
                state_events.append(ev.data)

        assert any(e.get("rep_logged") for e in state_events) is has_evidence
        if not has_evidence:
            return
        rep = next(e["rep_logged"] for e in state_events if e.get("rep_logged"))
        assert rep["kind"] == "review"
        assert rep["quest_id"] == "arrays_hashing_two_sum"
        assert rep["title"] == "Two Sum"
        assert rep["memory_summary"]
