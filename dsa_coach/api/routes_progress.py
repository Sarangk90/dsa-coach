"""Progress mutation routes: solve, review, reschedule, interview date, takeaways."""

from __future__ import annotations

from datetime import date, datetime, timedelta

from fastapi import APIRouter, Header, HTTPException, Request

from dsa_coach.api.schemas import (
    CreateTakeawayRequest,
    RecordDrillRequest,
    RecordReviewRequest,
    RecordSolveRequest,
    RescheduleReviewRequest,
    UpdateInterviewDateRequest,
)
from dsa_coach.api.state import AppState
from dsa_coach.curriculum import resolve_canonical_quest_id
from dsa_coach.domain.review_scheduling import anchor_relative_interval
from dsa_coach.services.progress_recorder import record_solve

from ..services.practice import AttemptConflictError, current, once, review

router = APIRouter(prefix="/api", tags=["progress"])


def _state(request: Request) -> AppState:
    return request.app.state.coach


@router.post("/progress/solve")
async def solve_quest(
    payload: RecordSolveRequest,
    request: Request,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> dict:
    st = _state(request)

    async def write() -> dict:
        outcome = await record_solve(
            st.db,
            st.user_id,
            payload.quest_id,
            success=payload.success,
            time_minutes=payload.time_minutes,
            hints_used=payload.hints_used,
            mode=payload.source,
        )
        if outcome is None:
            raise HTTPException(
                status_code=404, detail=f"Unknown quest_id: {payload.quest_id}"
            )

        return {
            "quest_id": outcome.quest_id,
            "title": outcome.title,
            "pattern_id": outcome.pattern_id,
            "pattern_progress": outcome.pattern_progress,
            "already_completed": outcome.already_completed,
            "milestone_awarded": outcome.milestone_awarded,
            "total_quests_completed": outcome.total_quests_completed,
            "completed_at": outcome.completed_at.isoformat()
            if outcome.completed_at
            else None,
        }

    return await once(
        st.db, st.user_id, "solve", idempotency_key, payload.model_dump(), write
    )


@router.post("/progress/review")
async def review_quest(
    payload: RecordReviewRequest,
    request: Request,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> dict:
    st = _state(request)
    outcome = await review(
        st.db,
        st.user_id,
        payload.quest_id,
        success=payload.success,
        hints_used=payload.hints_used,
        next_review_in_days=payload.next_review_in_days,
        session_id=payload.session_id,
        key=idempotency_key,
    )
    if outcome is None:
        raise HTTPException(
            status_code=404,
            detail=f"Quest has not been completed yet: {payload.quest_id}",
        )

    result = {
        "quest_id": outcome.quest_id,
        "pattern_id": outcome.pattern_id,
        "review_count": outcome.review_count,
        "next_review_in_days": outcome.next_review_in_days,
        "next_review_date": outcome.next_review_date,
        "stability_days": outcome.stability_days,
        "memory_summary": outcome.memory_summary,
    }
    if payload.session_id:
        result.update(quest_id=payload.quest_id, pattern_id=None)
    return result


@router.post("/progress/reschedule")
async def reschedule_review(payload: RescheduleReviewRequest, request: Request) -> dict:
    st = _state(request)
    canonical = resolve_canonical_quest_id(payload.quest_id)
    today = datetime.now().date()
    async with st.db.transaction():
        comp = await st.db.get_quest_completion(st.user_id, canonical)
        if comp is None:
            raise HTTPException(
                status_code=404,
                detail=f"Quest has not been completed yet: {payload.quest_id}",
            )
        anchor = (comp.last_reviewed or comp.completed_at).date()
        comp.next_review_in = anchor_relative_interval(
            payload.days_from_now, anchor=anchor, today=today
        )
        await st.db.upsert_quest_completion(comp)

    next_date = today + timedelta(days=payload.days_from_now)
    return {
        "quest_id": canonical,
        "next_review_in_days": payload.days_from_now,
        "next_review_date": next_date.isoformat(),
    }


@router.put("/profile/interview-date")
async def update_interview_date(
    payload: UpdateInterviewDateRequest, request: Request
) -> dict:
    st = _state(request)
    if payload.interview_date is not None:
        try:
            date.fromisoformat(payload.interview_date)
        except ValueError as exc:
            raise HTTPException(
                status_code=422, detail="interview_date must be YYYY-MM-DD"
            ) from exc

    await st.db.set_interview_date(st.user_id, payload.interview_date)
    days_left = (
        (date.fromisoformat(payload.interview_date) - date.today()).days
        if payload.interview_date
        else None
    )
    return {
        "interview_date": payload.interview_date,
        "days_to_interview": days_left,
    }


@router.post("/patterns/{pattern_id}/takeaways", status_code=201)
async def create_takeaway(
    pattern_id: str, payload: CreateTakeawayRequest, request: Request
) -> dict:
    st = _state(request)
    item = await st.db.add_pattern_takeaway(
        user_id=st.user_id,
        pattern_id=pattern_id,
        takeaway=payload.takeaway,
        pitfall=payload.pitfall,
        session_id=payload.session_id,
    )
    return {
        "id": item.id,
        "pattern_id": item.pattern_id,
        "takeaway": item.takeaway,
        "pitfall": item.pitfall,
        "session_id": item.session_id,
        "created_at": item.created_at.isoformat(),
    }


@router.delete("/patterns/{pattern_id}/takeaways/{takeaway_id}")
async def delete_takeaway(pattern_id: str, takeaway_id: str, request: Request) -> dict:
    st = _state(request)
    deleted = await st.db.delete_pattern_takeaway(st.user_id, takeaway_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Takeaway not found")
    return {"deleted": True, "id": takeaway_id, "pattern_id": pattern_id}


@router.post("/drill/record")
async def record_pattern_drill_result(
    payload: RecordDrillRequest,
    request: Request,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> dict:
    """Persist a Pattern Recognition Drill or inline recognition check outcome."""
    st = _state(request)

    async def write() -> dict:
        if payload.session_id:
            session = await st.db.get_session(payload.session_id)
            if (
                not session
                or session.user_id != st.user_id
                or session.session_type == "mock"
                or session.metadata.get("mock_started_at")
            ):
                raise AttemptConflictError("Recognition is unavailable")
            item = current(session)
            if session.metadata.get("review_queue") and (
                not item
                or payload.quest_id != item["key"]
                or item.get("recognized")
                or item.get("revealed")
                or session.metadata.get("warmup_state") != "active"
                or item.get("activity") == "relearning"
                or item["status"] != "pending"
            ):
                raise AttemptConflictError("This practice is ungraded.")
            if item and item["status"] == "pending":
                item["recognized"] = True
                await st.db.update_session_metadata(
                    session.id, {"review_queue": session.metadata["review_queue"]}
                )
        stat = await st.db.record_pattern_recognition(
            st.user_id, payload.pattern_id, correct=payload.correct
        )
        return {
            "pattern_id": stat.pattern_id,
            "attempts": stat.attempts,
            "passes": stat.passes,
            "stability_days": stat.stability_days,
            "peak_stability_days": stat.peak_stability_days,
        }

    # Keep validation and both writes atomic even without an idempotency key.
    async with st.db.transaction():
        return await once(
            st.db, st.user_id, "drill", idempotency_key, payload.model_dump(), write
        )
