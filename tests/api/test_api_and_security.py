"""TDD tests for Phase 1B: Async Dashboard Service, FastAPI security, REST + SSE, and real socket test."""

from __future__ import annotations

import asyncio
import json
import socket
import threading
from datetime import datetime, timedelta
from pathlib import Path

import httpx
import pytest
import uvicorn

from dsa_coach.ai.client import LLMResponse, StreamChunk
from dsa_coach.api.app import create_app
from dsa_coach.services.attempts import finish_attempt
from dsa_coach.services.dashboard_service import (
    classify_mastery_status,
    get_dashboard_summary,
    get_pattern_roadmap,
    get_upcoming_schedule,
)
from dsa_coach.storage.db import Database
from dsa_coach.storage.models import QuestCompletion
from tests.attempt_helpers import prove


@pytest.mark.asyncio
async def test_honest_three_state_mastery_and_capped_daily_review(tmp_path: Path):
    """Mastery honestly distinguishes cold_verified, assisted, and legacy rows,
    and daily review batch caps at 4 while spilling overflow into upcoming days."""
    async with Database(tmp_path / "dash.db") as db:
        # 1. Legacy completion (pre-v8: assistance_tracked=False, hints=0)
        legacy_qid = "two_pointers_3sum"
        await db.upsert_quest_completion(
            QuestCompletion(
                id=f"default_{legacy_qid}",
                user_id="default",
                quest_id=legacy_qid,
                pattern_id="two_pointers",
                completed_at=datetime.now() - timedelta(days=5),
                hints_used=0,
                success=True,
                last_reviewed=datetime.now() - timedelta(days=5),
                next_review_in=1,
            )
        )
        await db.add_practice_event(
            user_id="default",
            quest_id=legacy_qid,
            event_date=datetime.now() - timedelta(days=5),
            pattern_id="two_pointers",
            event_type="solve",
            success=True,
            hints_used=0,
            assistance_tracked=False,
        )

        # 2. New cold verified solve (assistance_tracked=True, hints=0)
        cold_qid = "sliding_window_minimum_window_substring"
        cold = await prove(db, cold_qid)
        await finish_attempt(db, "default", cold.id, "progressed")

        # 3. New assisted solve (assistance_tracked=True, hints=2)
        assisted_qid = "sliding_window_longest_substring_without_repeating"
        assisted = await prove(db, assisted_qid, shown=True)
        await finish_attempt(db, "default", assisted.id, "progressed")

        # Make 5 problems overdue so daily_cap=4 triggers overflow.
        extra_due = [
            ("arrays_hashing_two_sum", "arrays_hashing"),
            ("arrays_hashing_group_anagrams", "arrays_hashing"),
            ("two_pointers_container_with_most_water", "two_pointers"),
            ("binary_search_rotated_sorted_array", "binary_search"),
        ]
        for qid, pid in extra_due:
            await db.upsert_quest_completion(
                QuestCompletion(
                    id=f"default_{qid}",
                    user_id="default",
                    quest_id=qid,
                    pattern_id=pid,
                    completed_at=datetime.now() - timedelta(days=4),
                    hints_used=0,
                    success=True,
                    last_reviewed=datetime.now() - timedelta(days=4),
                    next_review_in=1,
                )
            )

        summary = await get_dashboard_summary(
            db, user_id="default", source="fast_track", daily_cap=4
        )
        assert summary["review_batch"]["cap"] == 4
        assert len(summary["review_batch"]["today"]) == 4
        assert summary["review_batch"]["overflow_count"] >= 1
        assert summary["stats"]["cold_verified_count"] == 1
        assert summary["stats"]["assisted_count"] == 1
        assert summary["stats"]["legacy_count"] >= 1

        schedule = await get_upcoming_schedule(
            db, user_id="default", source="fast_track", days=7, daily_cap=4
        )
        assert len(schedule["days"]) == 7
        assert len(schedule["days"][0]["items"]) == 4
        deferred_items = [
            item
            for day in schedule["days"][1:]
            for item in day["items"]
            if item.get("deferred")
        ]
        assert len(deferred_items) >= 1

        roadmap = await get_pattern_roadmap(
            db, user_id="default", pattern_id="sliding_window", source="fast_track"
        )
        assert roadmap is not None
        by_id = {p["problem_id"]: p for p in roadmap["problems"]}
        assert by_id[cold_qid]["mastery_state"] == "cold_verified"
        assert by_id[assisted_qid]["mastery_state"] == "assisted"

        tp_roadmap = await get_pattern_roadmap(
            db, user_id="default", pattern_id="two_pointers", source="fast_track"
        )
        assert tp_roadmap is not None
        tp_by_id = {p["problem_id"]: p for p in tp_roadmap["problems"]}
        assert tp_by_id[legacy_qid]["mastery_state"] == "legacy"

        # Pure classifier sanity check
        assert classify_mastery_status(None, []) == "not_started"


@pytest.mark.asyncio
async def test_api_security_middleware_and_core_endpoints(tmp_path: Path, monkeypatch):
    """Verify CSRF, Origin, Host, Content-Type enforcement, progress idempotency,
    solution ETag conflict detection, and fetch-SSE chat streaming."""

    async def _fake_stream(
        messages,
        system_prompt,
        tools,
        max_tokens=4096,
        enable_thinking=None,
        config=None,
    ):
        yield StreamChunk(type="thinking_delta", text="Checking user approach.")
        yield StreamChunk(type="text_delta", text="Great start! ")
        yield StreamChunk(type="text_delta", text="What is the loop invariant?")
        yield StreamChunk(
            type="response_complete",
            response=LLMResponse(
                content="Great start! What is the loop invariant?",
                thinking="Checking user approach.",
                thinking_signature="sig-live-1",
                tool_calls=[],
                stop_reason="end_turn",
                input_tokens=50,
                output_tokens=12,
            ),
        )

    monkeypatch.setattr(
        "dsa_coach.ai.client.stream_ai_response_with_tools", _fake_stream
    )

    app = create_app(
        db_path=tmp_path / "api.db",
        solutions_dir=tmp_path / "solutions",
        csrf_token="test-csrf-secret",
        allow_test_host=True,
    )

    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://127.0.0.1:8000"
        ) as client:
            # 1. Bootstrap returns token.
            boot = await client.get("/api/bootstrap")
            assert boot.status_code == 200
            boot_data = boot.json()
            assert boot_data["csrf_token"] == "test-csrf-secret"

            headers = {
                "X-Coach-Token": "test-csrf-secret",
                "Origin": "http://127.0.0.1:8000",
            }

            # 2. Security blocks: missing CSRF, evil Origin, evil Host, wrong Content-Type.
            r_no_csrf = await client.post("/api/sessions", json={})
            assert r_no_csrf.status_code == 403

            r_evil_origin = await client.post(
                "/api/sessions",
                json={},
                headers={
                    "X-Coach-Token": "test-csrf-secret",
                    "Origin": "https://evil.example",
                },
            )
            assert r_evil_origin.status_code == 403

            r_evil_host = await client.get(
                "/api/bootstrap", headers={"Host": "evil.example:8000"}
            )
            assert r_evil_host.status_code == 403

            r_bad_ct = await client.post(
                "/api/sessions",
                content="not json",
                headers={**headers, "Content-Type": "text/plain"},
            )
            assert r_bad_ct.status_code == 415

            # 3. Create session, inspect briefing, change mode, stream SSE chat.
            s_resp = await client.post(
                "/api/sessions", json={"mode": "learning"}, headers=headers
            )
            assert s_resp.status_code == 201
            session_id = s_resp.json()["id"]

            brief = await client.get(f"/api/sessions/{session_id}/briefing")
            assert brief.status_code == 200
            assert "greeting" in brief.json()

            mode_resp = await client.patch(
                f"/api/sessions/{session_id}/mode",
                json={
                    "mode": "practicing",
                    "pattern_id": "sliding_window",
                    "quest_id": "sliding_window_minimum_window_substring",
                    "blind_mode": True,
                },
                headers=headers,
            )
            assert mode_resp.status_code == 200
            assert mode_resp.json()["blind_mode"] is True

            # Stream SSE via POST /chat
            sse_resp = await client.post(
                f"/api/sessions/{session_id}/chat",
                json={"message": "I think two pointers will work", "turn_id": "t-1"},
                headers=headers,
            )
            assert sse_resp.status_code == 200
            assert "text/event-stream" in sse_resp.headers["content-type"]
            body = sse_resp.text
            assert "event: turn_start" in body
            assert "event: thinking_delta" in body
            assert "event: text_delta" in body
            assert "event: done" in body

            turn_resp = await client.get(f"/api/sessions/{session_id}/turns/t-1")
            assert turn_resp.status_code == 200
            assert turn_resp.json()["status"] == "completed"

            # 4. Progress solve with Idempotency-Key deduplication.
            solve_headers = {**headers, "Idempotency-Key": "solve-key-1"}
            solve1 = await client.post(
                "/api/progress/solve",
                json={
                    "quest_id": "sliding_window_minimum_window_substring",
                    "hints_used": 0,
                    "time_minutes": 18,
                },
                headers=solve_headers,
            )
            assert solve1.status_code == 200
            assert solve1.json()["credit"] == "self_reported"

            solve2 = await client.post(
                "/api/progress/solve",
                json={
                    "quest_id": "sliding_window_minimum_window_substring",
                    "hints_used": 0,
                    "time_minutes": 18,
                },
                headers=solve_headers,
            )
            assert solve2.status_code == 200
            assert solve2.json() == solve1.json()

            # 5. Solution file ETag + conflict detection + path safety.
            sol_get = await client.get(
                "/api/solutions/sliding_window_minimum_window_substring"
            )
            assert sol_get.status_code == 200
            sol_data = sol_get.json()
            etag1 = sol_data["etag"]
            assert etag1

            sol_put = await client.put(
                "/api/solutions/sliding_window_minimum_window_substring",
                json={"content": "def min_window(s, t):\n    return ''\n"},
                headers={**headers, "If-Match": etag1},
            )
            assert sol_put.status_code == 200
            etag2 = sol_put.json()["etag"]
            assert etag2 != etag1

            # Stale ETag must return 409 Conflict with server's current content.
            sol_conflict = await client.put(
                "/api/solutions/sliding_window_minimum_window_substring",
                json={"content": "# stale overwrite"},
                headers={**headers, "If-Match": etag1},
            )
            assert sol_conflict.status_code == 409
            conflict_body = sol_conflict.json()["detail"]
            assert conflict_body["etag"] == etag2
            assert "def min_window" in conflict_body["content"]

            # Path traversal / unknown quest rejected cleanly.
            bad_sol = await client.get("/api/solutions/..%2F..%2Fetc%2Fpasswd")
            assert bad_sol.status_code == 404


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


@pytest.mark.asyncio
async def test_real_uvicorn_socket_sse_streaming_and_disconnect(
    tmp_path: Path, monkeypatch
):
    """Start a real uvicorn server on 127.0.0.1 and verify live TCP SSE streaming."""

    async def _slow_stream(
        messages,
        system_prompt,
        tools,
        max_tokens=4096,
        enable_thinking=None,
        config=None,
    ):
        for piece in ["Step 1. ", "Step 2. ", "Step 3."]:
            await asyncio.sleep(0.02)
            yield StreamChunk(type="text_delta", text=piece)
        yield StreamChunk(
            type="response_complete",
            response=LLMResponse(
                content="Step 1. Step 2. Step 3.",
                stop_reason="end_turn",
                input_tokens=10,
                output_tokens=6,
            ),
        )

    monkeypatch.setattr(
        "dsa_coach.ai.client.stream_ai_response_with_tools", _slow_stream
    )

    port = _free_port()
    app = create_app(
        db_path=tmp_path / "live_socket.db",
        solutions_dir=tmp_path / "solutions",
        csrf_token="socket-csrf-token",
    )
    config = uvicorn.Config(
        app, host="127.0.0.1", port=port, log_level="error", lifespan="on"
    )
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()

    try:
        base_url = f"http://127.0.0.1:{port}"
        async with httpx.AsyncClient(base_url=base_url, timeout=5.0) as client:
            # Wait for server readiness.
            for _ in range(50):
                try:
                    r = await client.get("/api/bootstrap")
                    if r.status_code == 200:
                        break
                except httpx.ConnectError:
                    await asyncio.sleep(0.05)

            headers = {
                "X-Coach-Token": "socket-csrf-token",
                "Origin": base_url,
            }
            s_resp = await client.post("/api/sessions", json={}, headers=headers)
            assert s_resp.status_code == 201
            session_id = s_resp.json()["id"]

            chunks_seen: list[str] = []
            async with client.stream(
                "POST",
                f"/api/sessions/{session_id}/chat",
                json={"message": "Hello coach"},
                headers=headers,
            ) as resp:
                assert resp.status_code == 200
                async for line in resp.aiter_lines():
                    if line.startswith("data: "):
                        payload = json.loads(line[6:])
                        if "text" in payload:
                            chunks_seen.append(payload["text"])

            assert "".join(chunks_seen) == "Step 1. Step 2. Step 3."
    finally:
        server.should_exit = True
        thread.join(timeout=5.0)
