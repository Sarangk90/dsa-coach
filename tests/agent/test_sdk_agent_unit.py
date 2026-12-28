"""Unit tests for SDKCoachAgent internal workflow hooks.

These tests avoid real model/network calls and validate state transitions
that are critical during refactors.
"""

from __future__ import annotations

from typing import cast

import pytest

from dsa_coach.agent.sdk_agent import SDKCoachAgent
from dsa_coach.agent.workflows import SessionMode
from dsa_coach.storage.db import Database
from dsa_coach.tools.registry import ToolResult


@pytest.fixture
async def db(tmp_path):
    async with Database(tmp_path / "agent.db") as database:
        yield database


@pytest.mark.asyncio
async def test_apply_workflow_hook_start_and_complete_quest_transitions(db):
    agent = SDKCoachAgent(db=db)

    await agent._apply_workflow_hook(
        "start_quest",
        ToolResult(success=True, data={"quest_id": "q1", "pattern_id": "graphs"}),
    )
    assert agent.workflow.state.mode == SessionMode.PRACTICING
    assert agent.workflow.state.current_quest == "q1"
    assert agent.workflow.state.current_pattern == "graphs"

    await agent._apply_workflow_hook(
        "complete_quest",
        ToolResult(success=True, data={"quest_id": "q1", "status": "recorded"}),
    )
    assert SessionMode(agent.workflow.state.mode) == SessionMode.GREETING
    assert agent.workflow.state.current_quest is None


@pytest.mark.asyncio
async def test_apply_workflow_hook_diagnose_understanding_enters_learning(db):
    agent = SDKCoachAgent(db=db)

    await agent._apply_workflow_hook(
        "diagnose_understanding",
        ToolResult(success=True, data={"pattern_id": "dynamic_programming"}),
    )

    assert agent.workflow.state.mode == SessionMode.LEARNING
    assert agent.workflow.state.current_pattern == "dynamic_programming"


@pytest.mark.asyncio
async def test_apply_workflow_hook_ignores_failed_or_empty_results(db):
    agent = SDKCoachAgent(db=db)
    original_mode = agent.workflow.state.mode

    await agent._apply_workflow_hook(
        "start_quest", ToolResult(success=False, data={"quest_id": "q1"})
    )
    await agent._apply_workflow_hook("start_quest", ToolResult(success=True, data=None))

    assert agent.workflow.state.mode == original_mode
    assert agent.workflow.state.current_quest is None


@pytest.mark.asyncio
async def test_persist_workflow_state_preserves_existing_metadata_and_targets_active_session(
    db,
):
    """Workflow persistence must merge metadata (preserving active_curriculum_mode)
    and update the active session rather than clobbering a different latest session."""
    old = await db.create_session()
    await db.update_session_metadata(old.id, {"active_curriculum_mode": "neetcode_150"})
    latest = await db.create_session()
    agent = SDKCoachAgent(db=db)
    await agent.initialize(session_id=old.id)

    await agent._apply_workflow_hook(
        "start_quest",
        ToolResult(success=True, data={"quest_id": "q9", "pattern_id": "graphs"}),
    )

    active = await db.get_session(old.id)
    assert active.metadata["active_curriculum_mode"] == "neetcode_150"
    assert active.metadata["mode"] == SessionMode.PRACTICING.value
    assert active.metadata["current_quest"] == "q9"
    # Latest session was untouched because active session was targeted.
    assert (await db.get_session(latest.id)).metadata == latest.metadata

    # sync_workflow_from_session restores workflow state from the resumed session.
    agent.workflow.complete_quest()
    assert agent.workflow.state.mode == SessionMode.GREETING
    agent.sync_workflow_from_session()
    restored_mode = cast(SessionMode, agent.workflow.state.mode)
    assert restored_mode == SessionMode.PRACTICING
    assert agent.workflow.state.current_quest == "q9"
