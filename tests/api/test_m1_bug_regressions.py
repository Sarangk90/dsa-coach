"""TDD reproducer tests for Milestone 1 P0/P1/P2 audit fixes."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta
from pathlib import Path

import httpx
import pytest

from dsa_coach.agent.sdk_agent import SDKCoachAgent
from dsa_coach.ai.client import LLMResponse, StreamChunk, ToolCall
from dsa_coach.api.app import create_app
from dsa_coach.services.dashboard_service import get_practice_matrix_async
from dsa_coach.storage.db import Database
from dsa_coach.storage.models import ConceptUnderstanding, QuestCompletion
from dsa_coach.tools.pattern_learning import list_patterns


@pytest.mark.asyncio
async def test_learning_mixin_writes_serialized_by_write_guard(tmp_path: Path):
    """P0 (#1): LearningMixin writes must survive a concurrent failing transaction."""
    async with Database(tmp_path / "learning_guard.db") as db:
        entered = asyncio.Event()

        async def _failing_tx():
            with pytest.raises(RuntimeError, match="abort-learning-tx"):
                async with db.transaction():
                    await db.create_session("default", session_type="must_rollback")
                    entered.set()
                    await asyncio.sleep(0.05)
                    raise RuntimeError("abort-learning-tx")

        async def _concurrent_learning_writes():
            await entered.wait()
            await db.add_mistake(
                user_id="default",
                quest_id="arrays_two_sum",
                pattern_id="arrays",
                mistake_type="off_by_one",
                description="Must not roll back with unrelated tx",
            )
            await db.upsert_concept_understanding(
                ConceptUnderstanding(
                    id="default_arrays_complement",
                    user_id="default",
                    pattern_id="arrays",
                    concept="complement_lookup",
                    understood=True,
                    diagnosed_at=datetime.now(),
                    taught_at=datetime.now(),
                    notes="",
                )
            )
            await db.record_teaching(
                user_id="default",
                pattern_id="arrays",
                concept="complement_lookup",
                student_response="understood",
            )
            await db.upsert_daily_log(
                user_id="default", problems_delta=1, pattern_worked="arrays"
            )
            await db.add_milestone(
                user_id="default",
                milestone_type="first_solve",
                description="First solve survives rollback",
                pattern_id="arrays",
            )

        await asyncio.gather(_failing_tx(), _concurrent_learning_writes())

        # The failed transaction's session must have rolled back cleanly (NOT leaked via concurrent commit!).
        sessions = await db.list_sessions("default", include_empty=True)
        assert not any(s["session_type"] == "must_rollback" for s in sessions)

        mistakes = await db.get_all_mistakes("default")
        assert len(mistakes) == 1
        assert mistakes[0]["description"] == "Must not roll back with unrelated tx"
        concepts = await db.get_all_concepts("default")
        assert len(concepts) == 1
        assert len(await db.get_teaching_history("default", "arrays")) == 1
        assert len(await db.get_recent_milestones("default", days=7)) == 1
        weekly = await db.get_weekly_activity("default")
        assert weekly["problems_solved"] == 1


@pytest.mark.asyncio
async def test_api_reschedule_preserves_last_reviewed_timestamp(tmp_path: Path):
    """P1 (#2): POST /api/progress/reschedule must NOT overwrite last_reviewed with now()."""
    db_path = tmp_path / "reschedule.db"
    original_reviewed = datetime(2026, 6, 1, 10, 0, 0)
    qid = "sliding_window_minimum_window_substring"

    async with Database(db_path) as db:
        await db.upsert_quest_completion(
            QuestCompletion(
                id=f"default_{qid}",
                user_id="default",
                quest_id=qid,
                pattern_id="sliding_window",
                completed_at=original_reviewed - timedelta(days=2),
                last_reviewed=original_reviewed,
                next_review_in=1,
                review_count=2,
            )
        )

    app = create_app(
        db_path=db_path,
        solutions_dir=tmp_path / "solutions",
        csrf_token="tok",
        allow_test_host=True,
    )
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://testserver"
        ) as client,
    ):
        resp = await client.post(
            "/api/progress/reschedule",
            json={"quest_id": qid, "days_from_now": 3},
            headers={"X-Coach-Token": "tok"},
        )
        assert resp.status_code == 200
        expected_due = (datetime.now().date() + timedelta(days=3)).isoformat()
        assert resp.json()["next_review_date"] == expected_due

    async with Database(db_path) as db:
        comp = await db.get_quest_completion("default", qid)
        assert comp is not None
        assert comp.last_reviewed == original_reviewed
        actual_due = (
            comp.last_reviewed.date() + timedelta(days=comp.next_review_in)
        ).isoformat()
        assert actual_due == expected_due


@pytest.mark.asyncio
async def test_run_stream_preserves_multi_iteration_text_and_refreshes_context(
    tmp_path: Path, monkeypatch
):
    """P1 (#4): Multi-iteration tool turns preserve narration & refresh student context mid-loop."""
    seen_system_prompts: list[str] = []
    call_idx = 0

    async def _two_iter_stream(
        messages,
        system_prompt,
        tools,
        max_tokens=4096,
        enable_thinking=None,
        config=None,
    ):
        nonlocal call_idx
        call_idx += 1
        seen_system_prompts.append(str(system_prompt))
        if call_idx == 1:
            yield StreamChunk(type="text_delta", text="Let me pull up Two Sum.")
            yield StreamChunk(
                type="response_complete",
                response=LLMResponse(
                    content="Let me pull up Two Sum.",
                    tool_calls=[
                        ToolCall(
                            id="tc_start_1",
                            name="start_quest",
                            arguments={
                                "quest_id": "arrays_two_sum",
                                "open_browser": False,
                            },
                        )
                    ],
                    stop_reason="tool_use",
                ),
            )
        else:
            yield StreamChunk(
                type="text_delta",
                text="Ready! What brute-force baseline comes to mind?",
            )
            yield StreamChunk(
                type="response_complete",
                response=LLMResponse(
                    content="Ready! What brute-force baseline comes to mind?",
                    stop_reason="end_turn",
                ),
            )

    monkeypatch.setattr(
        "dsa_coach.ai.client.stream_ai_response_with_tools", _two_iter_stream
    )

    async with Database(tmp_path / "stream_iter.db") as db:
        agent = SDKCoachAgent(
            db=db,
            allow_browser=False,
            solutions_dir=tmp_path / "solutions",
        )
        await agent.initialize()
        events = [ev async for ev in agent.run_stream("Let's do Two Sum", turn_id="t1")]

        done = next(ev for ev in events if ev.type == "done")
        # Both pre-tool narration and post-tool text must be preserved with clean separation.
        assert "Let me pull up Two Sum." in done.data["content"]
        assert "Ready! What brute-force baseline comes to mind?" in done.data["content"]
        assert "Let me pull up Two Sum.Ready!" not in done.data["content"], (
            "Iterations must not jam together without separator"
        )

        # Persisted assistant message must match done.content.
        msgs = await db.get_messages_by_turn(agent.session.session.id, "t1")
        asst = [m for m in msgs if m.role == "assistant"]
        assert len(asst) == 1
        assert asst[0].content == done.data["content"]

        # Second iteration's system prompt must see refreshed student context with canonical quest ID.
        assert len(seen_system_prompts) == 2
        assert "arrays_hashing_two_sum" in seen_system_prompts[1]


@pytest.mark.asyncio
async def test_blind_mode_masks_session_api_sse_and_tools(tmp_path: Path, monkeypatch):
    """P1 (#5): Blind Mode must never leak pattern_id/pattern_name in session JSON, SSE, or tools."""
    qid = "sliding_window_minimum_window_substring"
    call_idx = 0

    async def _blind_tool_stream(
        messages,
        system_prompt,
        tools,
        max_tokens=4096,
        enable_thinking=None,
        config=None,
    ):
        nonlocal call_idx
        call_idx += 1
        if call_idx == 1:
            yield StreamChunk(
                type="response_complete",
                response=LLMResponse(
                    content="",
                    tool_calls=[
                        ToolCall(id="tc_dash", name="get_dashboard", arguments={}),
                        ToolCall(
                            id="tc_rev",
                            name="review_code",
                            arguments={
                                "quest_id": qid,
                                "code": "def min_window(s, t): pass",
                            },
                        ),
                    ],
                    stop_reason="tool_use",
                ),
            )
        else:
            yield StreamChunk(
                type="text_delta", text="What invariant holds for your range?"
            )
            yield StreamChunk(
                type="response_complete",
                response=LLMResponse(
                    content="What invariant holds for your range?",
                    stop_reason="end_turn",
                ),
            )

    monkeypatch.setattr(
        "dsa_coach.ai.client.stream_ai_response_with_tools", _blind_tool_stream
    )

    app = create_app(
        db_path=tmp_path / "blind_seal.db",
        solutions_dir=tmp_path / "solutions",
        csrf_token="tok",
        allow_test_host=True,
    )
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://testserver"
        ) as client,
    ):
        create_resp = await client.post(
            "/api/sessions",
            json={
                "mode": "reviewing",
                "pattern_id": "sliding_window",
                "quest_id": qid,
                "blind_mode": True,
            },
            headers={"X-Coach-Token": "tok"},
        )
        assert create_resp.status_code == 201
        sess = create_resp.json()
        assert sess["blind_mode"] is True
        # Session API must mask current_pattern and metadata pattern while blind_mode is active.
        assert sess["current_pattern"] is None
        assert sess["metadata"].get("current_pattern") is None

        chat_resp = await client.post(
            f"/api/sessions/{sess['id']}/chat",
            json={"message": "Review my code"},
            headers={"X-Coach-Token": "tok"},
        )
        assert chat_resp.status_code == 200
        body = chat_resp.text
        assert "sliding window" not in body.lower()

        import json

        parsed_events: list[tuple[str, dict]] = []
        for block in body.strip().split("\n\n"):
            ev_name = ""
            ev_data = ""
            for line in block.splitlines():
                if line.startswith("event: "):
                    ev_name = line[7:].strip()
                elif line.startswith("data: "):
                    ev_data = line[6:].strip()
            if ev_name and ev_data:
                parsed_events.append((ev_name, json.loads(ev_data)))

        dash_ev = next(
            d
            for e, d in parsed_events
            if e == "tool_result" and d["name"] == "get_dashboard"
        )
        assert dash_ev["data"]["current_quest"]["pattern_id"] is None
        assert dash_ev["data"]["current_quest"]["pattern_name"] is None
        assert dash_ev["data"]["weak_patterns"] == []

        rev_ev = next(
            d
            for e, d in parsed_events
            if e == "tool_result" and d["name"] == "review_code"
        )
        assert rev_ev["data"]["pattern"] is None
        assert rev_ev["data"]["hints"] == {}

        state_ev = next(d for e, d in parsed_events if e == "state_updated")
        assert state_ev["workflow_state"]["current_pattern"] is None

        done_ev = next(d for e, d in parsed_events if e == "done")
        assert done_ev["workflow_state"]["current_pattern"] is None


@pytest.mark.asyncio
async def test_mastered_concept_excluded_from_struggling_concepts(tmp_path: Path):
    """P2 (#7): A concept explained 2+ times then mastered must leave get_struggling_concepts."""
    async with Database(tmp_path / "struggling.db") as db:
        await db.record_teaching(
            "default", "sliding_window", "Window Shrinking", "confused"
        )
        await db.record_teaching(
            "default", "sliding_window", "Window Shrinking", "understood"
        )
        await db.upsert_concept_understanding(
            ConceptUnderstanding(
                id="default_sliding_window_Window Shrinking",
                user_id="default",
                pattern_id="sliding_window",
                concept="Window Shrinking",
                understood=True,
                diagnosed_at=datetime.now(),
                taught_at=datetime.now(),
                notes="Nailed it",
            )
        )
        struggling = await db.get_struggling_concepts("default")
        assert not any(c["concept"] == "Window Shrinking" for c in struggling)


@pytest.mark.asyncio
async def test_start_quest_uses_injected_solutions_dir_and_preserves_metadata(
    tmp_path: Path,
):
    """P2 (#8): start_quest uses agent's solutions_dir and preserves existing session metadata."""
    custom_sol_dir = tmp_path / "isolated_solutions"
    async with Database(tmp_path / "sol_dir.db") as db:
        agent = SDKCoachAgent(
            db=db,
            allow_browser=False,
            solutions_dir=custom_sol_dir,
        )
        await agent.initialize()
        sid = agent.session.session.id
        await db.update_session_metadata(sid, {"custom_marker": "keep_me"})

        result = await agent.tools.execute(
            "start_quest",
            db=db,
            user_id="default",
            session_id=sid,
            allow_browser=False,
            solutions_dir=custom_sol_dir,
            quest_id="arrays_two_sum",
            open_browser=False,
        )
        assert result.success
        assert Path(result.data["solution_file"]).is_relative_to(custom_sol_dir)
        assert Path(result.data["solution_file"]).exists()

        refreshed = await db.get_session(sid)
        assert refreshed is not None
        assert refreshed.metadata.get("custom_marker") == "keep_me"


@pytest.mark.asyncio
async def test_matrix_respects_explicit_future_days_and_list_patterns_avoids_n_plus_1(
    tmp_path: Path, monkeypatch
):
    """P2 (#9): matrix respects explicit future_days; list_patterns batches progress queries."""
    async with Database(tmp_path / "perf.db") as db:
        target = (datetime.now().date() + timedelta(days=25)).isoformat()
        await db.set_interview_date("default", target)

        matrix = await get_practice_matrix_async(
            db, user_id="default", source="fast_track", window_days=7, future_days=10
        )
        today_idx = matrix["days"].index(matrix["today"])
        future_count = len(matrix["days"]) - 1 - today_idx
        assert future_count == 10

        # Ensure list_patterns uses batch get_all_pattern_progress instead of N per-pattern selects.
        per_pattern_calls = 0
        orig = db.get_pattern_progress

        async def _counting_get_pattern_progress(*args, **kwargs):
            nonlocal per_pattern_calls
            per_pattern_calls += 1
            return await orig(*args, **kwargs)

        monkeypatch.setattr(db, "get_pattern_progress", _counting_get_pattern_progress)
        res = await list_patterns(db, mode="fast_track", user_id="default")
        assert res.success
        assert per_pattern_calls == 0
