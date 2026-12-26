"""Open an attempt, record that a solution was shown, and finish it honestly."""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime

from fastapi import APIRouter, HTTPException, Request

from dsa_coach.api.routes_solutions import resolve_safe_solution_path
from dsa_coach.api.schemas import CreateAttemptRequest, FinishAttemptRequest
from dsa_coach.api.state import AppState
from dsa_coach.runner import get_problem_spec
from dsa_coach.services.attempts import (
    finish_attempt,
    learner_state,
    open_practice,
    peek_attempt,
    record_solution_shown,
    session_attempt,
    shown_points,
    shown_solutions,
)
from dsa_coach.services.practice import (
    AttemptConflictError,
    practice_activity,
    resolve,
    review,
)
from dsa_coach.storage.models import Attempt

router = APIRouter(prefix="/api/attempts", tags=["attempts"])


def _state(request: Request) -> AppState:
    return request.app.state.coach


async def own_attempt(st: AppState, attempt_id: str) -> Attempt:
    attempt = await st.db.get_attempt(attempt_id)
    if attempt is None or attempt.user_id != st.user_id:
        raise HTTPException(404, "Attempt not found")
    return attempt


async def _view(st: AppState, attempt: Attempt) -> dict:
    """Describe an attempt. A review or mock never names its problem."""
    today = datetime.now().date()
    shown = await shown_solutions(st.db, attempt)
    view = {
        "id": attempt.id,
        "kind": attempt.kind,
        "status": attempt.status,
        "has_tests": get_problem_spec(attempt.quest_id) is not None,
        "coded": attempt.passed_at is not None,
        "solution_shown_today": any(at.date() == today for at in shown),
        "draft_code": attempt.draft_code,
        "state": await learner_state(st.db, st.user_id, attempt.quest_id),
        "points": await shown_points(st.db, attempt),
    }
    if attempt.kind == "practice":
        view["quest_id"] = attempt.quest_id
    return view


@router.post("")
async def create_attempt(payload: CreateAttemptRequest, request: Request) -> dict:
    """Open or continue the attempt behind the editor."""
    st = _state(request)
    session = None
    if payload.session_id:
        session = await st.db.get_session(payload.session_id)
        if session is None or session.user_id != st.user_id:
            raise HTTPException(404, "Session unavailable")
    if session and session.metadata.get("review_queue"):
        if resolve(session, payload.quest_id) != session.current_quest:
            raise AttemptConflictError("Question changed. Reload this session.")
        question = await session_attempt(st.db, session)
        if question is None:
            raise AttemptConflictError("This question has ended.")
        return await _view(st, question)

    _quest, canonical, path = resolve_safe_solution_path(
        payload.quest_id, st.solutions_dir
    )
    visible = payload.saved_solution_visible
    attempt = await open_practice(
        st.db,
        st.user_id,
        canonical,
        session_id=payload.session_id,
        source=payload.source,
        saved_code=path.read_text(encoding="utf-8") if visible else None,
        saved_at=datetime.fromtimestamp(path.stat().st_mtime),
        blank=not visible,
    )
    return await _view(st, attempt)


@router.get("/current")
async def current_attempt(session_id: str, request: Request) -> dict | None:
    """Return the open attempt of the session's problem. Never change anything."""
    st = _state(request)
    session = await st.db.get_session(session_id)
    if session is None or session.user_id != st.user_id:
        raise HTTPException(404, "Session unavailable")
    attempt = await peek_attempt(st.db, session)
    return await _view(st, attempt) if attempt else None


@router.get("/{attempt_id}")
async def get_attempt(attempt_id: str, request: Request) -> dict:
    st = _state(request)
    return await _view(st, await own_attempt(st, attempt_id))


@router.post("/{attempt_id}/solution")
async def show_solution(attempt_id: str, request: Request) -> dict:
    """Record that the learner asked for the solution. The coach then shows it."""
    st = _state(request)
    attempt = await own_attempt(st, attempt_id)
    if attempt.kind == "practice":
        await record_solution_shown(st.db, attempt_id, "walkthrough")
    else:
        session_id = attempt.session_id or ""
        async with st.session_lock(session_id):
            await practice_activity(st.db, session_id, attempt_id, "relearn")
    return await _view(st, await own_attempt(st, attempt_id))


@router.post("/{attempt_id}/finish")
async def finish(
    attempt_id: str, payload: FinishAttemptRequest, request: Request
) -> dict:
    st = _state(request)
    attempt = await own_attempt(st, attempt_id)
    if attempt.kind == "practice":
        result = await finish_attempt(st.db, st.user_id, attempt_id, payload.outcome)
        return asdict(result)
    moved = await review(
        st.db,
        st.user_id,
        attempt_id,
        session_id=attempt.session_id,
        success=payload.outcome != "missed",
        key=attempt_id,
        outcome=payload.outcome,
    )
    assert moved is not None
    return asdict(moved)
