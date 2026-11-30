"""TDD tests for streaming SDKCoachAgent, tool replay, set_mode, and briefing."""

from __future__ import annotations

from pathlib import Path

import pytest

from dsa_coach.agent.sdk_agent import SDKCoachAgent
from dsa_coach.agent.workflows import SessionMode
from dsa_coach.ai.client import LLMResponse, StreamChunk, ToolCall
from dsa_coach.storage.db import Database


@pytest.mark.asyncio
async def test_agent_run_stream_handles_tool_loop_and_preserves_focus(
    tmp_path: Path, monkeypatch
):
    """run_stream streams deltas, executes tools, preserves start_quest focus, and saves turn_id."""
    call_count = 0

    async def _fake_stream(
        messages,
        system_prompt,
        tools,
        max_tokens=4096,
        enable_thinking=None,
        config=None,
    ):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            yield StreamChunk(type="thinking_delta", text="Need to start the quest.")
            yield StreamChunk(
                type="response_complete",
                response=LLMResponse(
                    content="",
                    thinking="Need to start the quest.",
                    thinking_signature="sig-1",
                    tool_calls=[
                        ToolCall(
                            id="tu_start_1",
                            name="start_quest",
                            arguments={
                                "quest_id": "sliding_window_minimum_window_substring",
                                "open_browser": False,
                            },
                        )
                    ],
                    stop_reason="tool_use",
                    input_tokens=100,
                    output_tokens=20,
                ),
            )
        else:
            yield StreamChunk(type="text_delta", text="Ready! ")
            yield StreamChunk(
                type="text_delta", text="What invariant defines a valid window?"
            )
            yield StreamChunk(
                type="response_complete",
                response=LLMResponse(
                    content="Ready! What invariant defines a valid window?",
                    thinking="",
                    thinking_signature="",
                    tool_calls=[],
                    stop_reason="end_turn",
                    input_tokens=140,
                    output_tokens=30,
                ),
            )

    monkeypatch.setattr(
        "dsa_coach.ai.client.stream_ai_response_with_tools", _fake_stream
    )

    async with Database(tmp_path / "agent.db") as db:
        agent = SDKCoachAgent(
            db=db, user_id="default", allow_browser=False, enable_mcp=False
        )
        await agent.initialize()

        events = [
            ev
            async for ev in agent.run_stream(
                "Let's practice Minimum Window Substring", turn_id="turn-42"
            )
        ]

        event_types = [ev.type for ev in events]
        assert "turn_start" in event_types
        assert "thinking_delta" in event_types
        assert "tool_start" in event_types
        assert "tool_result" in event_types
        assert "text_delta" in event_types
        assert "state_updated" in event_types
        assert event_types[-1] == "done"

        # Crucial regression check: start_quest focus must NOT be clobbered by metadata persistence!
        session_id = agent.session.session.id
        persisted = await db.get_session(session_id)
        assert persisted is not None
        assert persisted.current_quest == "sliding_window_minimum_window_substring"
        assert persisted.current_pattern == "sliding_window"
        assert persisted.metadata["mode"] == SessionMode.PRACTICING.value

        # Tool calls and results persisted with turn_id and tool_use_id.
        msgs = await db.get_messages(session_id)
        tool_calls = [m for m in msgs if m.role == "tool_call"]
        tool_results = [m for m in msgs if m.role == "tool_result"]
        assert len(tool_calls) == 1
        assert tool_calls[0].tool_use_id == "tu_start_1"
        assert tool_calls[0].turn_id == "turn-42"
        assert len(tool_results) == 1
        assert tool_results[0].tool_use_id == "tu_start_1"

        # Resuming the session produces valid alternating roles (no consecutive user messages).
        agent2 = SDKCoachAgent(
            db=db, user_id="default", allow_browser=False, enable_mcp=False
        )
        resumed = await agent2.resume_session(session_id)
        assert resumed is not None
        llm_msgs = agent2.session.get_messages_for_llm()
        for prev, curr in zip(llm_msgs, llm_msgs[1:], strict=False):
            assert not (prev["role"] == "user" and curr["role"] == "user"), (
                f"Invalid consecutive user messages: {llm_msgs}"
            )


@pytest.mark.asyncio
async def test_agent_set_mode_and_daily_briefing(tmp_path: Path):
    """set_mode updates workflow + session focus + blind_mode; get_daily_briefing returns structured data."""
    async with Database(tmp_path / "briefing.db") as db:
        agent = SDKCoachAgent(
            db=db, user_id="default", allow_browser=False, enable_mcp=False
        )
        await agent.initialize()

        state = await agent.set_mode(
            SessionMode.REVIEWING,
            pattern_id="sliding_window",
            quest_id="sliding_window_minimum_window_substring",
            blind_mode=True,
        )
        assert state.mode == SessionMode.REVIEWING
        assert state.current_pattern == "sliding_window"
        assert state.current_quest == "sliding_window_minimum_window_substring"

        persisted = await db.get_session(agent.session.session.id)
        assert persisted is not None
        assert persisted.metadata["blind_mode"] is True
        assert persisted.current_quest == "sliding_window_minimum_window_substring"

        briefing = await agent.get_daily_briefing()
        assert "greeting" in briefing
        assert "due_reviews_count" in briefing
        assert "suggested_actions" in briefing
        assert isinstance(briefing["suggested_actions"], list)
