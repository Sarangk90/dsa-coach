"""TDD tests for Phase 4: Blind Mode leak audit, Pattern Drill, and Idempotent Takeaways."""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from pathlib import Path

import httpx
import pytest

from dsa_coach.ai.client import LLMResponse, StreamChunk
from dsa_coach.ai.student_context import _format_current_session, build_student_context
from dsa_coach.api.app import create_app
from dsa_coach.services import takeaway_service
from dsa_coach.services.dashboard_service import (
    get_dashboard_summary,
    get_pattern_roadmap,
)
from dsa_coach.services.drill_service import generate_pattern_drill
from dsa_coach.services.takeaway_service import extract_session_takeaways
from dsa_coach.storage.db import Database
from dsa_coach.storage.models import QuestCompletion, Session


@pytest.mark.asyncio
async def test_blind_mode_masks_pattern_across_student_context_and_solution_endpoint(
    tmp_path: Path,
):
    """Blind Mode must never leak pattern_id, pattern_name, or slug prefix in context or solution API."""
    async with Database(tmp_path / "blind.db") as db:
        session = await db.create_session(
            user_id="default",
            session_type="review",
            current_pattern="sliding_window",
            current_quest="sliding_window_minimum_window_substring",
        )
        updated = await db.update_session_metadata(session.id, {"blind_mode": True})
        assert updated is not None

        formatted = _format_current_session(updated)
        assert "BLIND MODE" in formatted
        assert "Sliding Window" not in formatted
        assert "sliding_window" not in formatted

        full_ctx = await build_student_context(db, "default", session_id=session.id)
        assert "BLIND MODE ACTIVE" in full_ctx

    # Also verify non-blind still displays pattern normally.
    normal_session = Session(
        id="s-norm",
        session_type="practice",
        current_pattern="sliding_window",
        current_quest="sliding_window_minimum_window_substring",
        metadata={"blind_mode": False},
    )
    assert "Sliding Window" in _format_current_session(normal_session)

    # Verify solution endpoint masks pattern & filename prefix in blind_mode=true.
    app = create_app(
        db_path=tmp_path / "blind_api.db",
        solutions_dir=tmp_path / "solutions",
        csrf_token="blind-csrf",
        allow_test_host=True,
    )
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://127.0.0.1:8000"
        ) as client:
            sol = await client.get(
                "/api/solutions/sliding_window_minimum_window_substring?blind_mode=true"
            )
            assert sol.status_code == 200
            data = sol.json()
            assert data["blind_masked"] is True
            assert data["pattern_id"] is None
            assert data["pattern_name"] is None
            assert data["approaches"] == []
            assert "sliding_window" not in data["path_display"]
            assert "Pattern:" not in data["content"]


def test_pattern_drill_returns_unlabeled_snippets_with_valid_choices():
    """Pattern Recognition Drill generates clean 4-choice items without leaking the answer."""
    items = generate_pattern_drill(count=5)
    assert len(items) == 5
    for item in items:
        assert len(item["choices"]) == 4
        choice_ids = {c["pattern_id"] for c in item["choices"]}
        assert item["correct_pattern_id"] in choice_ids
        assert item["signal_explanation"]
        assert item["prompt_snippet"]


@pytest.mark.parametrize("failure", [False, True])
async def test_takeaways_come_from_the_coach(tmp_path: Path, monkeypatch, failure):
    """The coach writes the takeaways. If the call fails, the text rules do."""
    asked = []

    async def stream(**kwargs):
        asked.append(kwargs)
        if failure:
            raise RuntimeError("no network")
        items = [{"takeaway": "Shrink while valid.", "pitfall": None}]
        response = LLMResponse(content=json.dumps({"items": items}))
        yield StreamChunk(type="response_complete", response=response)

    monkeypatch.setattr("dsa_coach.ai.client.stream_ai_response_with_tools", stream)
    monkeypatch.setattr(takeaway_service, "check_ai_available", lambda: (True, ""))
    async with Database(tmp_path / "takeaways.db") as db:
        session = await db.create_session(current_pattern="sliding_window")
        await db.add_message(session.id, "user", "When does the left side move?")
        await db.add_message(session.id, "assistant", "Key invariant: stay valid.")
        saved = await extract_session_takeaways(db, "default", session.id)
    expected = "Key invariant: stay valid." if failure else "Shrink while valid."
    assert [t["takeaway"] for t in saved["takeaways"]] == [expected]
    [call] = asked
    assert "When does the left side move?" in str(call["messages"])
    assert (call["max_tokens"], call["tools"]) == (400, [])


@pytest.mark.asyncio
async def test_takeaway_extraction_is_idempotent_and_accessible_via_finish_endpoint(
    tmp_path: Path,
):
    """Finishing a session extracts takeaways once and never duplicates on repeated calls."""
    async with Database(tmp_path / "takeaways.db") as db:
        session = await db.create_session(
            user_id="default",
            session_type="practice",
            current_pattern="sliding_window",
            current_quest="sliding_window_minimum_window_substring",
        )
        await db.add_message(
            session.id,
            "user",
            "I kept forgetting to shrink the left pointer while the window stayed valid.",
        )
        await db.add_message(
            session.id,
            "assistant",
            "Key invariant: expand right until valid, then shrink left while valid to minimize length. Common pitfall: decrementing formed after moving left instead of before.",
        )
        await db.add_message(session.id, "user", "Got it, now it passes in O(n)!")
        await db.add_message(
            session.id,
            "assistant",
            "Great job — remember to track character counts with a single formed counter so validity checks stay O(1).",
        )

        # Deterministic offline extraction (use_llm=False)
        res1 = await extract_session_takeaways(db, "default", session.id, use_llm=False)
        assert res1["extracted"] is True
        assert len(res1["takeaways"]) >= 1

        # Second call is a pure idempotent no-op.
        res2 = await extract_session_takeaways(db, "default", session.id, use_llm=False)
        assert res2["extracted"] is False
        stored = await db.get_pattern_takeaways("default", "sliding_window")
        assert len(stored) == len(res1["takeaways"])

    # Verify API endpoints /api/drill/patterns and POST /api/sessions/{id}/finish.
    app = create_app(
        db_path=tmp_path / "finish_api.db",
        solutions_dir=tmp_path / "solutions",
        csrf_token="finish-csrf",
        allow_test_host=True,
    )
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://127.0.0.1:8000"
        ) as client:
            headers = {
                "X-Coach-Token": "finish-csrf",
                "Origin": "http://127.0.0.1:8000",
            }
            drill = await client.get("/api/drill/patterns?count=5")
            assert drill.status_code == 200
            assert len(drill.json()["items"]) == 5

            s_resp = await client.post(
                "/api/sessions",
                json={"mode": "learning", "pattern_id": "graphs"},
                headers=headers,
            )
            sid = s_resp.json()["id"]
            fin = await client.post(
                f"/api/sessions/{sid}/finish", json={}, headers=headers
            )
            assert fin.status_code == 200
            assert "takeaways" in fin.json()


async def test_a_miss_today_shows_needs_a_refresh_everywhere(tmp_path: Path):
    quest, pattern = "arrays_hashing_two_sum", "arrays_hashing"
    now = datetime.now()
    async with Database(tmp_path / "miss.db") as db:
        await db.upsert_quest_completion(
            QuestCompletion(
                id="",
                quest_id=quest,
                pattern_id=pattern,
                completed_at=now - timedelta(days=9),
                last_reviewed=now,
                stability_days=30,
            )
        )
        await db.add_practice_event(
            "default", quest, pattern, "solve", event_date=now - timedelta(days=9)
        )
        await db.add_practice_event(
            "default", quest, pattern, "review", success=False, attempt_id="a"
        )
        stats = (await get_dashboard_summary(db))["stats"]
        assert stats["memory_health"] == {"fresh": 0, "fading": 0, "rusty": 1}
        roadmap = await get_pattern_roadmap(db, "default", pattern)
        assert roadmap is not None
        [row] = [p for p in roadmap["problems"] if p["problem_id"] == quest]
        assert (row["memory_state"], row["retrievability"]) == ("rusty", 0.0)
        assert roadmap["memory_state"] == "rusty"


async def test_a_claim_alone_has_no_memory_state(tmp_path: Path):
    quest, pattern = "arrays_hashing_two_sum", "arrays_hashing"
    now = datetime.now()
    async with Database(tmp_path / "claim.db") as db:
        await db.upsert_quest_completion(
            QuestCompletion(id="", quest_id=quest, pattern_id=pattern, completed_at=now)
        )
        await db.add_practice_event(
            "default", quest, pattern, "solve", event_date=now, credit="self_reported"
        )
        stats = (await get_dashboard_summary(db))["stats"]
        assert stats["memory_health"] == {"fresh": 0, "fading": 0, "rusty": 0}
        assert stats["readiness_score"] == 0
        roadmap = await get_pattern_roadmap(db, "default", pattern)
        assert roadmap is not None
        [row] = [p for p in roadmap["problems"] if p["problem_id"] == quest]
        assert (row["memory_state"], row["retrievability"]) == ("unseen", None)
