"""Regression tests for workflow state machine invariants."""

from __future__ import annotations

from dsa_coach.agent.workflows import (
    SessionMode,
    WorkflowManager,
    WorkflowState,
)


def test_workflow_state_round_trip_and_legacy_key_support():
    state = WorkflowState(mode=SessionMode.LEARNING, current_pattern="graphs")
    payload = state.to_dict()
    restored = WorkflowState.from_dict(payload)

    assert restored.mode == SessionMode.LEARNING
    assert restored.current_pattern == "graphs"

    legacy = WorkflowState.from_dict(
        {
            "mode": "practicing",
            "start_confidence": 42,  # Legacy key still supported
            "started_at": "not-a-date",
        }
    )
    assert legacy.mode == SessionMode.PRACTICING
    assert legacy.start_progress == 42


def test_workflow_manager_transitions():
    manager = WorkflowManager()
    assert manager.state.mode == SessionMode.GREETING

    manager.start_quest("q1", "arrays_hashing", progress=30)
    assert SessionMode(manager.state.mode) == SessionMode.PRACTICING
    assert manager.state.current_quest == "q1"
    assert manager.state.start_progress == 30

    manager.complete_quest()
    assert manager.state.mode == SessionMode.GREETING
    assert manager.state.current_quest is None

    manager.start_learning("graphs", progress=10)
    assert manager.state.mode == SessionMode.LEARNING
    assert manager.state.current_pattern == "graphs"

    manager.start_review()
    assert manager.state.mode == SessionMode.REVIEWING


def test_tool_availability_contract():
    manager = WorkflowManager()
    available = manager.get_available_tools()

    assert "get_dashboard" in available
    assert "start_quest" in available
    assert "list_patterns" in available
    assert "nonexistent_tool" not in available
