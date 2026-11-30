"""Regression tests for Principal-Engineer code-review findings."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta
from pathlib import Path

import httpx
import pytest

from dsa_coach.agent.sdk_agent import SDKCoachAgent
from dsa_coach.agent.workflows import SessionMode
from dsa_coach.ai.client import LLMResponse, StreamChunk
from dsa_coach.ai.student_context import build_student_context
from dsa_coach.api.app import create_app
from dsa_coach.storage.db import Database
from dsa_coach.storage.models import QuestCompletion


@pytest.mark.asyncio
async def test_standalone_write_isolated_from_concurrent_transaction_rollback(
    tmp_path: Path,
):
    """A standalone write running concurrently with a failing transaction must NOT roll back,
    and nested same-task transactions must be re-entrant without deadlocking."""
    async with Database(tmp_path / "iso.db") as db:
        s = await db.create_session("default")

        # Re-entrant nested transaction works without deadlock.
        async with db.transaction(), db.transaction():
            await db.add_message(s.id, "user", "nested ok")
        assert len(await db.get_messages(s.id)) == 1

        entered = asyncio.Event()

        async def _failing_tx():
            with pytest.raises(RuntimeError, match="abort-tx"):
                async with db.transaction():
                    entered.set()
                    await asyncio.sleep(0.05)
                    raise RuntimeError("abort-tx")

        async def _concurrent_msg():
            await entered.wait()
            await db.add_message(s.id, "user", "must survive rollback")

        await asyncio.gather(_failing_tx(), _concurrent_msg())
        contents = [m.content for m in await db.get_messages(s.id)]
        assert "must survive rollback" in contents


@pytest.mark.asyncio
async def test_cancel_event_persists_partial_text_and_cancelled_turn_status(
    tmp_path: Path, monkeypatch
):
    """Setting cancel_event mid-stream persists partial text and marks turn cancelled."""

    async def _stream(
        messages,
        system_prompt,
        tools,
        max_tokens=4096,
        enable_thinking=None,
        config=None,
    ):
        yield StreamChunk(type="text_delta", text="Partial intuition ")
        yield StreamChunk(type="text_delta", text="more text")
        yield StreamChunk(
            type="response_complete",
            response=LLMResponse(content="Partial intuition more text"),
        )

    monkeypatch.setattr("dsa_coach.ai.client.stream_ai_response_with_tools", _stream)

    async with Database(tmp_path / "cancel.db") as db:
        agent = SDKCoachAgent(db=db, allow_browser=False, enable_mcp=False)
        await agent.initialize()
        cancel_ev = asyncio.Event()

        async for ev in agent.run_stream(
            "Explain sliding window", turn_id="t-cancel", cancel_event=cancel_ev
        ):
            if ev.type == "text_delta":
                cancel_ev.set()

        sess = await db.get_session(agent.session.session.id)
        assert sess is not None
        assert sess.metadata["turn_statuses"]["t-cancel"] == "cancelled"
        msgs = await db.get_messages_by_turn(sess.id, "t-cancel")
        asst = [m for m in msgs if m.role == "assistant"]
        assert len(asst) == 1
        assert "Partial intuition" in asst[0].content


@pytest.mark.asyncio
async def test_blind_mode_masks_due_reviews_briefing_and_preserves_disk_pattern_header(
    tmp_path: Path,
):
    """Blind Mode masks due reviews, briefing greeting, 409 conflicts, and never strips disk Pattern:."""
    async with Database(tmp_path / "blind_full.db") as db:
        qid = "sliding_window_minimum_window_substring"
        await db.upsert_quest_completion(
            QuestCompletion(
                id=f"default_{qid}",
                user_id="default",
                quest_id=qid,
                pattern_id="sliding_window",
                completed_at=datetime.now() - timedelta(days=5),
                last_reviewed=datetime.now() - timedelta(days=5),
                next_review_in=1,
            )
        )
        agent = SDKCoachAgent(db=db, allow_browser=False, enable_mcp=False)
        await agent.initialize()
        await agent.set_mode(
            SessionMode.REVIEWING,
            pattern_id="sliding_window",
            quest_id=qid,
            blind_mode=True,
        )

        ctx = await build_student_context(
            db, "default", session_id=agent.session.session.id
        )
        assert "(Sliding Window)" not in ctx
        assert "sliding_window_minimum_window_substring" not in ctx

        brief = await agent.get_daily_briefing()
        assert "Sliding Window" not in brief["greeting"]
        assert brief["current_quest"]["quest_id"] == qid
        assert brief["current_quest"]["pattern_name"] is None
        cont = next(
            a for a in brief["suggested_actions"] if a["id"] == "continue_quest"
        )
        assert cont["quest_id"] == qid

    # Verify Blind Mode PUT preserves disk `Pattern:` line and masks 409 response.
    app = create_app(
        db_path=tmp_path / "blind_put.db",
        solutions_dir=tmp_path / "solutions",
        csrf_token="bp-csrf",
        allow_test_host=True,
    )
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://127.0.0.1:8000"
        ) as client:
            headers = {"X-Coach-Token": "bp-csrf", "Origin": "http://127.0.0.1:8000"}
            g = await client.get(
                "/api/solutions/sliding_window_minimum_window_substring?blind_mode=true"
            )
            assert g.status_code == 200
            etag1 = g.json()["etag"]
            assert "Pattern:" not in g.json()["content"]

            p = await client.put(
                "/api/solutions/sliding_window_minimum_window_substring?blind_mode=true",
                json={"content": g.json()["content"] + "\n# edited in blind mode\n"},
                headers={**headers, "If-Match": etag1},
            )
            assert p.status_code == 200

            # Non-blind GET still has original Pattern: header intact on disk!
            g_normal = await client.get(
                "/api/solutions/sliding_window_minimum_window_substring?blind_mode=false"
            )
            assert "Pattern: sliding_window" in g_normal.json()["content"]

            # Stale blind PUT gets masked 409 conflict content.
            c = await client.put(
                "/api/solutions/sliding_window_minimum_window_substring?blind_mode=true",
                json={"content": "# stale"},
                headers={**headers, "If-Match": etag1},
            )
            assert c.status_code == 409
            assert "Pattern:" not in c.json()["detail"]["content"]


@pytest.mark.asyncio
async def test_session_messages_validates_and_normalizes_replayed_visual_traces(
    tmp_path: Path,
):
    """Session reload normalizes GraphEdge aliases and skips malformed visual traces."""
    app = create_app(
        db_path=tmp_path / "replay_trace.db",
        solutions_dir=tmp_path / "solutions",
        csrf_token="rt-csrf",
        allow_test_host=True,
    )
    async with app.router.lifespan_context(app):
        db = app.state.coach.db
        s = await db.create_session("default")
        # 1. Malformed trace (missing kind) — must be ignored on replay.
        await db.add_message(
            s.id,
            "tool_call",
            "Calling show_visual_trace",
            tool_name="show_visual_trace",
            tool_args={"title": "broken"},
            tool_use_id="bad_1",
        )
        # 2. Valid graph trace using source/target aliases — must normalize to from/to.
        await db.add_message(
            s.id,
            "tool_call",
            "Calling show_visual_trace",
            tool_name="show_visual_trace",
            tool_args={
                "kind": "graph",
                "title": "DAG",
                "steps": [
                    {
                        "label": "s1",
                        "explanation": "e1",
                        "nodes": [
                            {"id": "A", "label": "A"},
                            {"id": "B", "label": "B"},
                        ],
                        "edges": [{"source": "A", "target": "B"}],
                    }
                ],
            },
            tool_use_id="ok_1",
        )

        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://127.0.0.1:8000"
        ) as client:
            resp = await client.get(f"/api/sessions/{s.id}/messages")
            assert resp.status_code == 200
            traces = resp.json()["visual_traces"]
            assert len(traces) == 1
            edge = traces[0]["trace"]["steps"][0]["edges"][0]
            assert edge["from"] == "A"
            assert edge["to"] == "B"
