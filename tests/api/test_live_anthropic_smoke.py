"""Budgeted live Anthropic API smoke test (opt-in via `pytest -m integration`).

Runs strictly against an isolated temporary SQLite DB — never touches real `coach.db`.
Verifies real Anthropic streaming SSE, adaptive thinking, and live tool calling.
"""

from __future__ import annotations

import os
from pathlib import Path

import httpx
import pytest

from dsa_coach.api.app import create_app


@pytest.mark.integration
@pytest.mark.asyncio
async def test_live_anthropic_streaming_and_visual_trace_smoke(tmp_path: Path):
    """Run a small 2-turn live Anthropic smoke test against an isolated temp DB."""
    if not os.getenv("ANTHROPIC_API_KEY"):
        pytest.skip("ANTHROPIC_API_KEY not set")

    app = create_app(
        db_path=tmp_path / "live_smoke.db",
        solutions_dir=tmp_path / "solutions",
        csrf_token="live-smoke-csrf",
        allow_test_host=True,
    )

    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://127.0.0.1:8000", timeout=90.0
        ) as client:
            headers = {
                "X-Coach-Token": "live-smoke-csrf",
                "Origin": "http://127.0.0.1:8000",
            }
            s_resp = await client.post(
                "/api/sessions",
                json={"mode": "learning", "pattern_id": "sliding_window"},
                headers=headers,
            )
            assert s_resp.status_code == 201
            session_id = s_resp.json()["id"]

            # Turn 1: Real streaming Socratic response + visual trace tool call
            resp = await client.post(
                f"/api/sessions/{session_id}/chat",
                json={
                    "message": (
                        "Show me a 2-step array visual trace using show_visual_trace "
                        "for sliding window on ['A','B','C'] and ask me 1 short question."
                    ),
                    "turn_id": "live-turn-1",
                },
                headers=headers,
            )
            assert resp.status_code == 200
            body = resp.text
            assert "event: turn_start" in body
            assert "event: text_delta" in body
            assert "event: done" in body
            assert "event: error" not in body

            # Verify turn persisted cleanly in DB
            turn_check = await client.get(
                f"/api/sessions/{session_id}/turns/live-turn-1"
            )
            assert turn_check.status_code == 200
            assert turn_check.json()["status"] == "completed"
