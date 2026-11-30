"""TDD tests for Phase 5: Nested Pydantic ToolRegistry schemas and show_visual_trace tool."""

from __future__ import annotations

from pathlib import Path

import pytest

from dsa_coach.agent.sdk_agent import SDKCoachAgent
from dsa_coach.ai.client import LLMResponse, StreamChunk, ToolCall
from dsa_coach.storage.db import Database
from dsa_coach.tools.registry import ToolRegistry


@pytest.mark.asyncio
async def test_registry_generates_nested_json_schema_and_validates_visual_trace():
    """ToolRegistry emits nested JSON schema for show_visual_trace and rejects malformed payloads."""
    # Ensure consolidated tools are imported & registered.
    from dsa_coach.tools import consolidated  # noqa: F401

    registry = ToolRegistry()
    registered = registry.get_tool("show_visual_trace")
    assert registered is not None

    schema = registered.parameters_schema
    assert schema["type"] == "object"
    assert "kind" in schema["properties"]
    assert "steps" in schema["properties"]
    assert schema["properties"]["steps"]["type"] == "array"
    assert "items" in schema["properties"]["steps"]

    # Valid array trace succeeds and returns normalized dict.
    ok_res = await registry.execute(
        "show_visual_trace",
        kind="array",
        title="Minimum Window Substring",
        subtitle="Sliding window expansion and contraction",
        steps=[
            {
                "label": "Expand right to index 5",
                "explanation": "Window ADOBEC now covers A, B, C.",
                "state": {"left": 0, "right": 5, "formed": 3},
                "values": ["A", "D", "O", "B", "E", "C"],
                "pointers": {"L": 0, "R": 5},
                "window": [0, 5],
            }
        ],
    )
    assert ok_res.success is True
    assert ok_res.data["kind"] == "array"
    assert len(ok_res.data["steps"]) == 1

    # Malformed trace (unknown kind) is cleanly rejected.
    bad_kind = await registry.execute(
        "show_visual_trace",
        kind="hologram",
        title="Bad",
        steps=[{"label": "s1", "explanation": "e1"}],
    )
    assert bad_kind.success is False
    assert "Invalid" in (bad_kind.error or "")

    # Missing kind-specific data (array trace without values) is cleanly rejected.
    bad_missing = await registry.execute(
        "show_visual_trace",
        kind="array",
        title="Empty array steps",
        steps=[{"label": "s1", "explanation": "missing values"}],
    )
    assert bad_missing.success is False


@pytest.mark.asyncio
async def test_show_visual_trace_streams_event_and_persists_on_session_resume(
    tmp_path: Path, monkeypatch
):
    """Calling show_visual_trace during run_stream emits a visual_trace SSE event
    and persists the trace payload in tool_args for session reload."""
    call_num = 0

    async def _fake_stream(
        messages,
        system_prompt,
        tools,
        max_tokens=4096,
        enable_thinking=None,
        config=None,
    ):
        nonlocal call_num
        call_num += 1
        if call_num == 1:
            yield StreamChunk(
                type="response_complete",
                response=LLMResponse(
                    content="",
                    tool_calls=[
                        ToolCall(
                            id="tu_trace_1",
                            name="show_visual_trace",
                            arguments={
                                "kind": "graph",
                                "title": "Course Schedule Kahn's BFS",
                                "steps": [
                                    {
                                        "label": "Start with 0-indegree node 0",
                                        "explanation": "Course 0 has no prerequisites.",
                                        "nodes": [
                                            {
                                                "id": "0",
                                                "label": "0",
                                                "status": "active",
                                            },
                                            {
                                                "id": "1",
                                                "label": "1",
                                                "status": "default",
                                            },
                                        ],
                                        "edges": [
                                            {"from": "0", "to": "1", "directed": True}
                                        ],
                                        "frontier": ["0"],
                                        "frontier_label": "Queue",
                                    }
                                ],
                            },
                        )
                    ],
                    stop_reason="tool_use",
                ),
            )
        else:
            yield StreamChunk(
                type="text_delta", text="Step through the graph trace on the right."
            )
            yield StreamChunk(
                type="response_complete",
                response=LLMResponse(
                    content="Step through the graph trace on the right.",
                    stop_reason="end_turn",
                ),
            )

    monkeypatch.setattr(
        "dsa_coach.ai.client.stream_ai_response_with_tools", _fake_stream
    )

    async with Database(tmp_path / "trace.db") as db:
        agent = SDKCoachAgent(
            db=db, user_id="default", allow_browser=False, enable_mcp=False
        )
        await agent.initialize()
        events = [ev async for ev in agent.run_stream("Visualize Course Schedule")]
        trace_events = [ev for ev in events if ev.type == "visual_trace"]
        assert len(trace_events) == 1
        assert trace_events[0].data["kind"] == "graph"
        assert trace_events[0].data["title"] == "Course Schedule Kahn's BFS"

        # Persisted in DB for session resume.
        msgs = await db.get_messages(agent.session.session.id)
        trace_calls = [m for m in msgs if m.tool_name == "show_visual_trace"]
        assert len(trace_calls) >= 1
        assert trace_calls[0].tool_args is not None
        assert trace_calls[0].tool_args["kind"] == "graph"
