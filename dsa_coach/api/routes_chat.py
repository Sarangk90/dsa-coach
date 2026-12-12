"""Session lifecycle, briefing, mode switching, and fetch-SSE streaming chat routes."""

from __future__ import annotations

import asyncio
import contextlib
import json
import uuid
from collections.abc import AsyncIterator
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from pydantic import ValidationError

from dsa_coach.agent.sdk_agent import SDKCoachAgent
from dsa_coach.agent.workflows import SessionMode
from dsa_coach.ai.client import LLMConfig
from dsa_coach.api.schemas import (
    ChatTurnRequest,
    CreateSessionRequest,
    UpdateSessionModeRequest,
)
from dsa_coach.api.state import AppState
from dsa_coach.services.takeaway_service import extract_session_takeaways
from dsa_coach.storage.models import Session
from dsa_coach.tools.visual_trace import VisualTraceInput

router = APIRouter(prefix="/api/sessions", tags=["sessions"])


def _state(request: Request) -> AppState:
    return request.app.state.coach


def _serialize_session(session: Session) -> dict[str, Any]:
    meta = dict(session.metadata or {})
    blind_mode = bool(meta.get("blind_mode", False))
    if blind_mode:
        meta["current_pattern"] = None
    return {
        "id": session.id,
        "user_id": session.user_id,
        "created_at": session.created_at.isoformat(),
        "updated_at": session.updated_at.isoformat(),
        "session_type": session.session_type,
        "current_pattern": None if blind_mode else session.current_pattern,
        "current_quest": session.current_quest,
        "mode": meta.get("mode", SessionMode.GREETING.value),
        "blind_mode": blind_mode,
        "time_budget_mins": meta.get("time_budget_mins"),
        "metadata": meta,
    }


def _format_sse(event: str, data: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(data, default=str)}\n\n"


async def _load_agent_for_session(st: AppState, session_id: str) -> SDKCoachAgent:
    agent = SDKCoachAgent(
        db=st.db,
        user_id=st.user_id,
        allow_browser=False,
        solutions_dir=st.solutions_dir,
    )
    resumed = await agent.resume_session(session_id)
    if resumed is None:
        raise HTTPException(status_code=404, detail=f"Session not found: {session_id}")
    return agent


@router.get("")
async def list_sessions_endpoint(
    request: Request,
    limit: int = Query(default=25, ge=1, le=100),
    include_empty: bool = Query(default=True),
) -> dict:
    st = _state(request)
    rows = await st.db.list_sessions(
        user_id=st.user_id, limit=limit, include_empty=include_empty
    )
    return {"sessions": rows}


@router.post("", status_code=201)
async def create_session_endpoint(
    payload: CreateSessionRequest, request: Request
) -> dict:
    st = _state(request)
    agent = SDKCoachAgent(
        db=st.db,
        user_id=st.user_id,
        allow_browser=False,
        solutions_dir=st.solutions_dir,
    )
    await agent.initialize()
    mode_enum = SessionMode(payload.mode)
    await agent.set_mode(
        mode_enum,
        pattern_id=payload.pattern_id,
        quest_id=payload.quest_id,
        blind_mode=payload.blind_mode,
        time_budget_mins=payload.time_budget_mins,
    )
    session = agent.session.session
    assert session is not None
    return _serialize_session(session)


@router.get("/{session_id}")
async def get_session_endpoint(session_id: str, request: Request) -> dict:
    st = _state(request)
    session = await st.db.get_session(session_id)
    if session is None:
        raise HTTPException(status_code=404, detail=f"Session not found: {session_id}")
    return _serialize_session(session)


@router.get("/{session_id}/messages")
async def get_session_messages(
    session_id: str,
    request: Request,
    limit: int = Query(default=200, ge=1, le=500),
) -> dict:
    st = _state(request)
    session = await st.db.get_session(session_id)
    if session is None:
        raise HTTPException(status_code=404, detail=f"Session not found: {session_id}")

    raw_msgs = await st.db.get_messages(session_id, limit=limit)
    messages: list[dict[str, Any]] = []
    visual_traces: list[dict[str, Any]] = []

    for msg in raw_msgs:
        if msg.role in ("user", "assistant"):
            messages.append(
                {
                    "id": msg.id,
                    "role": msg.role,
                    "content": msg.content,
                    "thinking": msg.thinking,
                    "turn_id": msg.turn_id,
                    "created_at": msg.created_at.isoformat(),
                }
            )
        elif msg.role == "tool_call":
            if msg.tool_name == "show_visual_trace" and msg.tool_args:
                with contextlib.suppress(ValidationError):
                    normalized_trace = VisualTraceInput.model_validate(
                        msg.tool_args
                    ).model_dump(by_alias=True)
                    visual_traces.append(
                        {
                            "id": msg.id,
                            "turn_id": msg.turn_id,
                            "trace": normalized_trace,
                            "created_at": msg.created_at.isoformat(),
                        }
                    )
            messages.append(
                {
                    "id": msg.id,
                    "role": "tool_call",
                    "tool_name": msg.tool_name,
                    "tool_args": msg.tool_args,
                    "tool_use_id": msg.tool_use_id,
                    "turn_id": msg.turn_id,
                    "created_at": msg.created_at.isoformat(),
                }
            )

    return {
        "session": _serialize_session(session),
        "messages": messages,
        "visual_traces": visual_traces,
    }


@router.get("/{session_id}/briefing")
async def get_session_briefing(session_id: str, request: Request) -> dict:
    st = _state(request)
    agent = await _load_agent_for_session(st, session_id)
    return await agent.get_daily_briefing()


@router.patch("/{session_id}/mode")
async def update_session_mode(
    session_id: str, payload: UpdateSessionModeRequest, request: Request
) -> dict:
    st = _state(request)
    lock = st.session_lock(session_id)
    async with lock:
        agent = await _load_agent_for_session(st, session_id)
        await agent.set_mode(
            SessionMode(payload.mode),
            pattern_id=payload.pattern_id,
            quest_id=payload.quest_id,
            blind_mode=payload.blind_mode,
            time_budget_mins=payload.time_budget_mins,
        )
        session = await st.db.get_session(session_id)
        assert session is not None
        return _serialize_session(session)


@router.get("/{session_id}/turns/{turn_id}")
async def get_turn_status(session_id: str, turn_id: str, request: Request) -> dict:
    st = _state(request)
    session = await st.db.get_session(session_id)
    if session is None:
        raise HTTPException(status_code=404, detail=f"Session not found: {session_id}")

    statuses = (session.metadata or {}).get("turn_statuses") or {}
    msgs = await st.db.get_messages_by_turn(session_id, turn_id)
    status = statuses.get(turn_id)
    if status is None:
        if any(m.role == "assistant" for m in msgs):
            status = "completed"
        elif msgs:
            status = "in_progress"
        else:
            raise HTTPException(status_code=404, detail=f"Turn not found: {turn_id}")

    return {
        "session_id": session_id,
        "turn_id": turn_id,
        "status": status,
        "messages": [
            {
                "id": m.id,
                "role": m.role,
                "content": m.content,
                "thinking": m.thinking,
                "tool_name": m.tool_name,
                "created_at": m.created_at.isoformat(),
            }
            for m in msgs
        ],
    }


@router.post("/{session_id}/chat")
async def stream_chat_turn(
    session_id: str, payload: ChatTurnRequest, request: Request
) -> StreamingResponse:
    st = _state(request)
    # Validate session existence immediately so 404 returns a normal HTTP status.
    session = await st.db.get_session(session_id)
    if session is None:
        raise HTTPException(status_code=404, detail=f"Session not found: {session_id}")

    turn_id = payload.turn_id or str(uuid.uuid4())
    llm_config = LLMConfig.from_env()
    if payload.enable_thinking is not None:
        llm_config.enable_thinking = payload.enable_thinking

    async def _event_generator() -> AsyncIterator[str]:
        lock = st.session_lock(session_id)
        async with lock:
            agent = await _load_agent_for_session(st, session_id)
            cancel_event = asyncio.Event()
            stream = agent.run_stream(
                payload.message,
                turn_id=turn_id,
                config=llm_config,
                cancel_event=cancel_event,
            )
            try:
                async for ev in stream:
                    if await request.is_disconnected():
                        cancel_event.set()
                        continue
                    yield _format_sse(ev.type, ev.data)
            except asyncio.CancelledError:
                cancel_event.set()
                with contextlib.suppress(Exception):
                    async for _ in stream:
                        pass
                raise
            except Exception as exc:
                yield _format_sse("error", {"turn_id": turn_id, "message": str(exc)})

    return StreamingResponse(
        _event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.post("/{session_id}/finish")
async def finish_session_endpoint(session_id: str, request: Request) -> dict:
    """Wrap up a session and idempotently distill 1-2 takeaways into pattern_takeaways."""
    st = _state(request)
    session = await st.db.get_session(session_id)
    if session is None:
        raise HTTPException(status_code=404, detail=f"Session not found: {session_id}")
    lock = st.session_lock(session_id)
    async with lock:
        return await extract_session_takeaways(st.db, st.user_id, session_id)
