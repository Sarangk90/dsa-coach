"""TDD tests for FSRS power-law memory decay, v9 migration backfill, and recognition persistence."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from pathlib import Path

import pytest

from dsa_coach.domain.memory_decay import (
    DEFAULT_TARGET_RETENTION,
    INTERVIEW_TARGET_RETENTION,
    classify_memory_state,
    completion_retrievability,
    compute_retrievability,
    current_recall,
    days_until_target_retention,
    estimate_stability_from_history,
    human_memory_summary,
    initial_stability_for_solve,
    needs_refresh,
    update_stability,
)
from dsa_coach.domain.readiness import compute_decay_readiness
from dsa_coach.storage.db import SCHEMA_VERSION, Database
from dsa_coach.storage.models import PracticeEvent, QuestCompletion


def test_fsrs_power_law_retrievability_and_six_month_decay():
    """R(0, S)=1.0, R(S, S)=0.90, and 180-day decay drops honestly without a fake floor."""
    assert compute_retrievability(0.0, 5.0) == pytest.approx(1.0)
    assert compute_retrievability(10.0, 10.0) == pytest.approx(0.90, abs=1e-4)
    assert compute_retrievability(45.0, 45.0) == pytest.approx(0.90, abs=1e-4)

    # 6 months (180 days) after a single assisted solve (S=1.5d): genuinely decayed
    r_assisted_6mo = compute_retrievability(180.0, 1.5)
    assert 0.10 < r_assisted_6mo < 0.25
    assert classify_memory_state(r_assisted_6mo) == "rusty"

    # 6 months after a single cold solve (S=4d): rusty (~29%)
    r_cold_6mo = compute_retrievability(180.0, 4.0)
    assert 0.22 < r_cold_6mo < 0.36
    assert classify_memory_state(r_cold_6mo) == "rusty"

    # 6 months after 4 spaced blind recalls (S=45d): still warm (~72% fading)
    r_strong_6mo = compute_retrievability(180.0, 45.0)
    assert 0.65 < r_strong_6mo < 0.80
    assert classify_memory_state(r_strong_6mo) == "fading"


def test_stability_updates_reward_hard_cold_recalls_and_preserve_savings_effect():
    """Cold recall grows stability faster at lower R; assisted grows gently; miss drops cleanly."""
    s_easy, _ = update_stability(4.0, 4.0, 0.98, success=True, hints_used=0)
    s_hard, _ = update_stability(4.0, 4.0, 0.70, success=True, hints_used=0)
    assert s_hard > s_easy > 4.0

    s_assisted, _ = update_stability(4.0, 4.0, 0.70, success=True, hints_used=1)
    assert 4.0 < s_assisted < s_easy

    s_miss, peak_after_miss = update_stability(
        20.0, 20.0, 0.50, success=False, hints_used=1
    )
    assert 1.0 <= s_miss <= 8.0
    assert peak_after_miss == 20.0

    # Savings effect: relearning after a long decay rebounds faster toward peak_stability
    s_relearn, peak_relearn = update_stability(
        3.0, 32.0, 0.35, success=True, hints_used=0
    )
    assert s_relearn >= 15.0
    assert peak_relearn == 32.0


def test_days_until_target_retention_inverts_curve_and_tightens_for_interview():
    s = 10.0
    d_normal = days_until_target_retention(s, DEFAULT_TARGET_RETENTION)
    d_interview = days_until_target_retention(s, INTERVIEW_TARGET_RETENTION)
    assert d_interview == 10  # R(S, S) == 0.90 exactly
    assert d_normal > d_interview  # 0.85 allows ~16 days
    assert 15 <= d_normal <= 17


def test_human_memory_summary_avoids_math_jargon():
    assert "R=" not in human_memory_summary(0.92, 14.0)
    assert "Solid" in human_memory_summary(0.92, 14.0)
    assert "refresh" in human_memory_summary(0.72, 10.0).lower()
    assert "bring it back" in human_memory_summary(0.35, 4.0).lower()


def test_estimate_stability_from_history_distinguishes_practiced_vs_assisted():
    now = datetime(2026, 12, 12, 12, 0)
    c_weak = QuestCompletion(
        id="u_q1",
        quest_id="q1",
        pattern_id="sliding_window",
        completed_at=now - timedelta(days=90),
        hints_used=2,
        review_count=0,
    )
    c_strong = QuestCompletion(
        id="u_q2",
        quest_id="q2",
        pattern_id="sliding_window",
        completed_at=now - timedelta(days=120),
        hints_used=0,
        review_count=3,
        last_reviewed=now - timedelta(days=90),
    )
    strong_events = [
        PracticeEvent(
            id="e1",
            quest_id="q2",
            pattern_id="sliding_window",
            event_type="solve",
            event_date=now - timedelta(days=120),
            success=True,
            hints_used=0,
        ),
        PracticeEvent(
            id="e2",
            quest_id="q2",
            pattern_id="sliding_window",
            event_type="review",
            event_date=now - timedelta(days=116),
            success=True,
            hints_used=0,
        ),
        PracticeEvent(
            id="e3",
            quest_id="q2",
            pattern_id="sliding_window",
            event_type="review",
            event_date=now - timedelta(days=105),
            success=True,
            hints_used=0,
        ),
        PracticeEvent(
            id="e4",
            quest_id="q2",
            pattern_id="sliding_window",
            event_type="review",
            event_date=now - timedelta(days=90),
            success=True,
            hints_used=0,
        ),
    ]

    s_weak, _ = estimate_stability_from_history(c_weak, [])
    s_strong, peak_strong = estimate_stability_from_history(c_strong, strong_events)
    assert s_weak == pytest.approx(initial_stability_for_solve(True, 2))
    assert s_strong > 15.0
    assert peak_strong >= s_strong


def test_decay_readiness_drops_honestly_over_six_months():
    fresh = compute_decay_readiness(10, [0.96] * 10)
    decayed = compute_decay_readiness(10, [0.24] * 10)
    assert fresh == 96
    assert decayed == 24


@pytest.mark.asyncio
async def test_v9_migration_creates_backup_backfills_stability_and_persists_recognition(
    tmp_path: Path,
):
    """Upgrading a v8 DB creates a backup, preserves all rows, backfills stability, and adds recognition stats."""
    db_path = tmp_path / "legacy_v8.db"
    # Create a v8 DB with real-like completions and practice events
    async with Database(db_path) as db:
        now = datetime.now()
        await db.upsert_quest_completion(
            QuestCompletion(
                id="default_arrays_hashing_two_sum",
                user_id="default",
                quest_id="arrays_hashing_two_sum",
                pattern_id="arrays_hashing",
                completed_at=now - timedelta(days=100),
                hints_used=0,
                success=True,
                review_count=3,
                last_reviewed=now - timedelta(days=70),
                next_review_in=14,
            )
        )
        await db.upsert_quest_completion(
            QuestCompletion(
                id="default_sliding_window_best_time_to_buy_sell_stock",
                user_id="default",
                quest_id="sliding_window_best_time_to_buy_sell_stock",
                pattern_id="sliding_window",
                completed_at=now - timedelta(days=95),
                hints_used=2,
                success=True,
                review_count=0,
                next_review_in=1,
            )
        )
        # Simulate pre-v9 state by setting schema_version back to 8 and dropping v9 columns if present
        await db.conn.execute("DELETE FROM schema_version")
        await db.conn.execute("INSERT INTO schema_version (version) VALUES (8)")
        await db.conn.commit()

    # Re-open at v9 — should backup + migrate cleanly
    async with Database(db_path) as db:
        backups = list(
            (tmp_path / "backups").glob(
                f"legacy_v8.db.v{SCHEMA_VERSION}_premigrate.*.bak"
            )
        )
        assert len(backups) >= 1

        c_strong = await db.get_quest_completion("default", "arrays_hashing_two_sum")
        c_weak = await db.get_quest_completion(
            "default", "sliding_window_best_time_to_buy_sell_stock"
        )
        assert c_strong is not None
        assert c_weak is not None
        # Existing history preserved untouched
        assert c_strong.review_count == 3
        assert c_weak.hints_used == 2
        # Stability backfilled meaningfully
        assert c_strong.stability_days > c_weak.stability_days
        assert c_strong.peak_stability_days >= c_strong.stability_days

        # Recognition stats persist and update FSRS stability
        stat1 = await db.record_pattern_recognition(
            "default", "sliding_window", correct=True
        )
        assert stat1.attempts == 1
        assert stat1.passes == 1
        assert stat1.stability_days > 2.0

        stat2 = await db.record_pattern_recognition(
            "default", "sliding_window", correct=False
        )
        assert stat2.attempts == 2
        assert stat2.passes == 1
        assert stat2.stability_days < stat1.stability_days
        assert stat2.peak_stability_days == stat1.peak_stability_days


@pytest.mark.asyncio
async def test_dashboard_smart_review_plan_groups_by_pattern_when_rusty_and_interleaves_when_solid(
    tmp_path: Path,
):
    """Rusty patterns (R < 60%) group by pattern (blocked); fading solid items interleave across patterns."""
    from dsa_coach.services.dashboard_service import get_dashboard_summary

    now = datetime.now()
    async with Database(tmp_path / "plan.db") as db:
        # 2 rusty problems in sliding_window (90 days ago, S=2.0 -> R ~ 30%)
        for qid in (
            "sliding_window_minimum_window_substring",
            "sliding_window_longest_substring_without_repeating",
        ):
            await db.upsert_quest_completion(
                QuestCompletion(
                    id=f"default_{qid}",
                    quest_id=qid,
                    pattern_id="sliding_window",
                    completed_at=now - timedelta(days=90),
                    last_reviewed=now - timedelta(days=90),
                    next_review_in=1,
                    stability_days=2.0,
                    peak_stability_days=2.0,
                )
            )
        # 1 rusty problem in arrays_hashing
        await db.upsert_quest_completion(
            QuestCompletion(
                id="default_arrays_hashing_two_sum",
                quest_id="arrays_hashing_two_sum",
                pattern_id="arrays_hashing",
                completed_at=now - timedelta(days=90),
                last_reviewed=now - timedelta(days=90),
                next_review_in=1,
                stability_days=2.0,
                peak_stability_days=2.0,
            )
        )

        summary = await get_dashboard_summary(db, source="fast_track")
        assert summary["stats"]["memory_health"]["rusty"] >= 3
        plan = summary["smart_review_plan"]
        assert plan["mode"] == "rusty_pattern"
        assert plan["pattern_id"] == "sliding_window"
        assert len(plan["items"]) == 2
        assert all(i["pattern_id"] == "sliding_window" for i in plan["items"])

    # Now test solid / fading interleaved mode across distinct patterns
    async with Database(tmp_path / "interleaved.db") as db:
        for qid, pid in (
            ("arrays_hashing_two_sum", "arrays_hashing"),
            ("arrays_hashing_valid_anagram", "arrays_hashing"),
            ("sliding_window_minimum_window_substring", "sliding_window"),
        ):
            await db.upsert_quest_completion(
                QuestCompletion(
                    id=f"default_{qid}",
                    quest_id=qid,
                    pattern_id=pid,
                    completed_at=now - timedelta(days=12),
                    last_reviewed=now - timedelta(days=12),
                    next_review_in=7,
                    stability_days=12.0,
                    peak_stability_days=12.0,
                )
            )

        summary2 = await get_dashboard_summary(db, source="fast_track")
        plan2 = summary2["smart_review_plan"]
        assert plan2["mode"] == "fading_interleaved"
        first_two_patterns = {i["pattern_id"] for i in plan2["items"][:2]}
        assert len(first_two_patterns) == 2


@pytest.mark.asyncio
async def test_drill_record_api_persists_into_pattern_recognition_mastery(
    tmp_path: Path,
):
    """POST /api/drill/record persists recognition stats and feeds GET /api/patterns."""
    from httpx import ASGITransport, AsyncClient

    from dsa_coach.api.app import create_app

    app = create_app(
        db_path=tmp_path / "drill_api.db",
        solutions_dir=tmp_path / "solutions",
        csrf_token="tok",
    )
    async with app.router.lifespan_context(app):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://127.0.0.1") as ac:
            headers = {"X-Coach-Token": "tok", "Origin": "http://127.0.0.1"}
            r1 = await ac.post(
                "/api/drill/record",
                json={"pattern_id": "sliding_window", "correct": True},
                headers=headers,
            )
            assert r1.status_code == 200
            body = r1.json()
            assert body["attempts"] == 1
            assert body["passes"] == 1
            assert body["stability_days"] > 2.0

            pats = (await ac.get("/api/patterns?source=fast_track")).json()["patterns"]
            sw = next(p for p in pats if p["pattern_id"] == "sliding_window")
            assert sw["recognition_state"] == "fresh"
            assert sw["mastery_breakdown"]["recognition"] > 0


# ==================== Current memory after a miss ====================

TODAY = date(2026, 3, 10)


def _completion(**changes) -> QuestCompletion:
    fields = {
        "id": "c",
        "quest_id": "q",
        "pattern_id": "p",
        "completed_at": datetime(2026, 1, 1),
    }
    return QuestCompletion(**{**fields, **changes})


def _event(*, days_ago=0, success=True, credit=None, attempt_id=None) -> PracticeEvent:
    when = datetime.combine(TODAY, time(9)) - timedelta(days=days_ago)
    return PracticeEvent(
        id=f"{days_ago}{credit}",
        quest_id="q",
        pattern_id="p",
        event_type="review",
        event_date=when,
        success=success,
        credit=credit,
        attempt_id=attempt_id,
    )


@pytest.mark.parametrize("stability", [4, 30, 365])
def test_miss_needs_a_refresh_on_the_same_day(stability):
    c = _completion(
        last_reviewed=datetime.combine(TODAY, time(9)), stability_days=stability
    )
    events = [_event(days_ago=9), _event(success=False)]
    assert completion_retrievability(c, TODAY) == 1.0  # the reason for this rule
    assert current_recall(c, events, TODAY) == 0.0
    assert classify_memory_state(0.0) == "rusty"


@pytest.mark.parametrize(
    "credit, days_after, still",
    [
        ("coded", 1, False),
        ("explained", 1, False),
        ("both", 1, False),
        ("coded", 0, True),  # same day as the miss
        ("learning", 1, True),
        ("self_reported", 1, True),
        (None, 1, False),  # event from before v11
    ],
)
def test_what_ends_needs_a_refresh(credit, days_after, still):
    miss = _event(days_ago=5, success=False, attempt_id="a")
    after = _event(days_ago=5 - days_after, credit=credit)
    after.event_date += timedelta(hours=1)
    assert needs_refresh([miss, after]) is still
    assert needs_refresh([after, miss]) is still  # caller order has no effect


def test_a_later_miss_needs_a_new_refresh():
    recall = _event(days_ago=4, credit="coded")
    assert needs_refresh([_event(days_ago=5, success=False), recall]) is False
    assert needs_refresh([recall, _event(days_ago=1, success=False)]) is True
    assert needs_refresh([]) is False


def test_claims_alone_have_no_memory():
    c = _completion(completed_at=datetime.combine(TODAY, time(9)))
    assert current_recall(c, [_event(credit="self_reported")], TODAY) is None
    assert current_recall(c, [], TODAY) == 1.0  # solved before events existed


def test_a_claim_on_an_earlier_solve_keeps_its_memory():
    c = _completion(completed_at=datetime.combine(TODAY, time(9)) - timedelta(days=9))
    assert current_recall(c, [_event(credit="self_reported")], TODAY) == (
        completion_retrievability(c, TODAY)
    )


def test_next_day_recall_after_a_miss_uses_real_elapsed_time():
    s, peak = update_stability(30, 30, 0.9, success=False)
    r = compute_retrievability(1, s)
    assert update_stability(s, peak, r, success=True)[0] == pytest.approx(
        19.06, abs=0.01
    )
