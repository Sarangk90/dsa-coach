"""TDD tests guarding start_quest repercussions across Reviewing, Simulating, and Greeting modes."""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

import pytest

from dsa_coach.agent.sdk_agent import SDKCoachAgent
from dsa_coach.agent.workflows import SessionMode
from dsa_coach.ai.client import LLMResponse, StreamChunk, ToolCall
from dsa_coach.storage.db import Database
from dsa_coach.storage.models import QuestCompletion


@pytest.mark.asyncio
async def test_start_quest_preserves_reviewing_and_simulating_modes_and_emits_open_workbench(
    tmp_path: Path, monkeypatch
):
    """Calling start_quest during REVIEWING or SIMULATING must NOT clobber mode or drop record_review."""
    now = datetime.now()

    async def _run_with_start_quest(
        mode: SessionMode, blind: bool
    ) -> tuple[SessionMode, set[str], list[dict]]:
        calls = 0

        async def _fake_stream(messages, system_prompt, tools, **kwargs):
            nonlocal calls
            calls += 1
            if calls == 1:
                yield StreamChunk(
                    type="response_complete",
                    response=LLMResponse(
                        content="",
                        tool_calls=[
                            ToolCall(
                                id="tc_sq",
                                name="start_quest",
                                arguments={"quest_id": "arrays_hashing_two_sum"},
                            )
                        ],
                        stop_reason="tool_use",
                    ),
                )
            else:
                yield StreamChunk(type="text_delta", text="Workbench opened!")
                yield StreamChunk(
                    type="response_complete",
                    response=LLMResponse(content="Workbench opened!"),
                )

        monkeypatch.setattr(
            "dsa_coach.ai.client.stream_ai_response_with_tools", _fake_stream
        )
        async with Database(tmp_path / f"sq_{mode.value}.db") as db:
            await db.upsert_quest_completion(
                QuestCompletion(
                    id="default_arrays_hashing_two_sum",
                    quest_id="arrays_hashing_two_sum",
                    pattern_id="arrays_hashing",
                    completed_at=now - timedelta(days=5),
                    last_reviewed=now - timedelta(days=5),
                    next_review_in=1,
                )
            )
            agent = SDKCoachAgent(
                db=db, allow_browser=False, solutions_dir=tmp_path / f"sol_{mode.value}"
            )
            await agent.initialize()
            await agent.set_mode(mode, blind_mode=blind)

            state_events = []
            async for ev in agent.run_stream("lets do it in code"):
                if ev.type == "state_updated":
                    state_events.append(ev.data)

            tool_names = {t["name"] for t in agent.get_tools_for_llm()}
            return agent.workflow.state.mode, tool_names, state_events

    # 1. REVIEWING stays REVIEWING and keeps record_review available + emits open_workbench!
    rev_mode, rev_tools, rev_events = await _run_with_start_quest(
        SessionMode.REVIEWING, True
    )
    assert rev_mode == SessionMode.REVIEWING
    assert "record_review" in rev_tools
    assert any(e.get("open_workbench") is True for e in rev_events)

    # 2. SIMULATING stays SIMULATING (does not kill Mock clock / interviewer persona)
    sim_mode, sim_tools, sim_events = await _run_with_start_quest(
        SessionMode.SIMULATING, True
    )
    assert sim_mode == SessionMode.SIMULATING
    assert "complete_quest" in sim_tools
    assert any(e.get("open_workbench") is True for e in sim_events)

    # 3. GREETING + already-solved problem -> transitions to REVIEWING (not PRACTICING!)
    greet_mode, greet_tools, greet_events = await _run_with_start_quest(
        SessionMode.GREETING, False
    )
    assert greet_mode == SessionMode.REVIEWING
    assert "record_review" in greet_tools
    assert any(e.get("open_workbench") is True for e in greet_events)


@pytest.mark.asyncio
async def test_start_quest_on_unsolved_problem_from_greeting_transitions_to_practicing(
    tmp_path: Path, monkeypatch
):
    """Starting an unsolved problem from GREETING still transitions to PRACTICING."""
    calls = 0

    async def _fake_stream(messages, system_prompt, tools, **kwargs):
        nonlocal calls
        calls += 1
        if calls == 1:
            yield StreamChunk(
                type="response_complete",
                response=LLMResponse(
                    content="",
                    tool_calls=[
                        ToolCall(
                            id="tc_sq_new",
                            name="start_quest",
                            arguments={"quest_id": "arrays_hashing_two_sum"},
                        )
                    ],
                    stop_reason="tool_use",
                ),
            )
        else:
            yield StreamChunk(type="text_delta", text="Let's code!")
            yield StreamChunk(
                type="response_complete",
                response=LLMResponse(content="Let's code!"),
            )

    monkeypatch.setattr(
        "dsa_coach.ai.client.stream_ai_response_with_tools", _fake_stream
    )

    async with Database(tmp_path / "sq_new.db") as db:
        agent = SDKCoachAgent(
            db=db, allow_browser=False, solutions_dir=tmp_path / "sol_new"
        )
        await agent.initialize()
        async for _ in agent.run_stream("Let's code Two Sum"):
            pass
        assert agent.workflow.state.mode == SessionMode.PRACTICING
        assert agent.workflow.state.current_quest == "arrays_hashing_two_sum"


@pytest.mark.asyncio
async def test_start_quest_blind_mode_strips_pattern_from_solution_file(tmp_path: Path):
    """In Blind Mode, start_quest must not leak the pattern slug in solution_file."""
    from dsa_coach.tools.session_quest import start_quest

    async with Database(tmp_path / "sq_blind.db") as db:
        res = await start_quest(
            db=db,
            quest_id="two_sum",
            user_id="default",
            allow_browser=False,
            solutions_dir=tmp_path / "solutions",
            blind_mode=True,
        )
        assert res.success is True
        assert res.data["quest_id"] == "arrays_hashing_two_sum"
        assert res.data["pattern_id"] is None
        assert res.data["pattern_name"] is None
        assert res.data["solution_file"] == "solutions/two_sum.py"
        assert "arrays_hashing" not in res.data["solution_file"]
        assert res.data["workbench_opened"] is True
