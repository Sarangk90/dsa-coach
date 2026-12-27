"""Dashboard, schedule, matrix, pattern roadmap, and bootstrap routes."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query, Request

from dsa_coach.ai.client import PREFERRED_PROVIDER, check_ai_available
from dsa_coach.api.state import AppState
from dsa_coach.remote import is_remote
from dsa_coach.services.dashboard_service import (
    DEFAULT_DAILY_REVIEW_CAP,
    get_dashboard_summary,
    get_pattern_roadmap,
    get_pattern_roadmaps,
    get_pattern_standings,
    get_practice_matrix_async,
    get_upcoming_schedule,
)
from dsa_coach.services.drill_service import generate_pattern_drill

router = APIRouter(prefix="/api", tags=["dashboard"])


def _state(request: Request) -> AppState:
    return request.app.state.coach


@router.get("/bootstrap")
async def bootstrap(request: Request) -> dict:
    """Return per-launch CSRF token and server runtime capabilities."""
    st = _state(request)
    ai_ok, ai_msg = check_ai_available()
    return {
        "csrf_token": st.csrf_token,
        "version": "1.0.0",
        "remote": is_remote(),
        "ai": {
            "available": ai_ok,
            "provider": PREFERRED_PROVIDER,
            "message": ai_msg,
        },
    }


@router.get("/dashboard")
async def dashboard_summary(
    request: Request,
    source: str = Query(default="fast_track"),
    daily_cap: int = Query(default=DEFAULT_DAILY_REVIEW_CAP, ge=1, le=20),
) -> dict:
    st = _state(request)
    return await get_dashboard_summary(
        st.db, user_id=st.user_id, source=source, daily_cap=daily_cap
    )


@router.get("/schedule")
async def upcoming_schedule(
    request: Request,
    source: str = Query(default="fast_track"),
    days: int = Query(default=7, ge=1, le=30),
    daily_cap: int = Query(default=DEFAULT_DAILY_REVIEW_CAP, ge=1, le=20),
) -> dict:
    st = _state(request)
    return await get_upcoming_schedule(
        st.db, user_id=st.user_id, source=source, days=days, daily_cap=daily_cap
    )


@router.get("/matrix")
async def practice_matrix(
    request: Request,
    source: str = Query(default="fast_track"),
    window_days: int = Query(default=21, ge=7, le=90),
    future_days: int | None = Query(default=None, ge=1, le=30),
) -> dict:
    st = _state(request)
    return await get_practice_matrix_async(
        st.db,
        user_id=st.user_id,
        source=source,
        window_days=window_days,
        future_days=future_days,
    )


@router.get("/patterns")
async def list_patterns_endpoint(
    request: Request,
    source: str = Query(default="fast_track"),
) -> dict:
    st = _state(request)
    roadmaps = await get_pattern_roadmaps(st.db, user_id=st.user_id, source=source)
    return {"source": source, "patterns": roadmaps}


@router.get("/patterns/{pattern_id}")
async def pattern_detail(
    pattern_id: str,
    request: Request,
    source: str = Query(default="fast_track"),
) -> dict:
    st = _state(request)
    roadmap = await get_pattern_roadmap(
        st.db, user_id=st.user_id, pattern_id=pattern_id, source=source
    )
    if roadmap is None:
        raise HTTPException(status_code=404, detail=f"Pattern not found: {pattern_id}")
    return roadmap


@router.get("/drill/patterns")
async def pattern_drill(
    request: Request,
    count: int = Query(default=5, ge=1, le=10),
    source: str = Query(default="fast_track"),
) -> dict:
    """Return unlabeled 3-minute Pattern Recognition Drill items weighted toward weak patterns."""
    st = _state(request)
    standings = await get_pattern_standings(st.db, st.user_id, source)
    started = [s for s in standings.values() if s.score > 0]
    weak = [s.pattern_id for s in sorted(started, key=lambda s: s.score)[:6]]
    return {
        "items": generate_pattern_drill(count=count, weak_patterns=weak, source=source)
    }
