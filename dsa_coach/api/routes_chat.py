"""Session lifecycle, briefing, mode switching, and fetch-SSE streaming chat routes."""

from __future__ import annotations

import asyncio
import contextlib
import json
import re
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime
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

from ..curriculum import get_problem_name
from ..services.practice import AttemptConflictError, current
from .practice import Action, active_daily, advance, finish_mock, launch, ref

router = APIRouter(prefix="/api/sessions", tags=["sessions"])


def _state(request: Request) -> AppState:
    return request.app.state.coach


def _can_show_trace(session: Session) -> bool:
    # The learner-facing diagram is independent of private tool arguments.
    return not (
        (
            session.metadata.get("blind_mode")
            and (session.session_type != "learn" or current(session) is not None)
        )
        or session.metadata.get("mock_started_at")
        or session.session_type == "mock"
    )


_VISUAL = re.compile(
    r"(?:\x60{3,}|~{3,})[ \t]*(?:dsviz|mermaid)\b.*?(?:(?:\x60{3,}|~{3,})|\Z)",
    re.S | re.I,
)


_MARKER = re.compile(r"\x60+|~+")
_CLOSE = re.compile(r"\x60{3,}|~{3,}")


def _blind_chunk(text: str, final: bool = False) -> tuple[str, str]:
    """Release prose now, retaining only a possible visual fence across events."""
    if final:
        return _VISUAL.sub("Diagram hidden during blind practice.", text), ""
    output = []
    start = 0
    while marker := _MARKER.search(text, start):
        output.append(text[start : marker.start()])
        end = marker.end()
        if end == len(text):
            return "".join(output), text[marker.start() :]
        if end - marker.start() >= 3:
            language = text[end:].lstrip(" \t").lower()
            if any(name.startswith(language) for name in ("mermaid", "dsviz")):
                return "".join(output), text[marker.start() :]
            if re.match(r"(?:dsviz|mermaid)\b", language):
                closing = _CLOSE.search(text, end)
                if not closing:
                    return "".join(output), text[marker.start() :]
                output.append("Diagram hidden during blind practice.")
                start = closing.end()
                continue
        output.append(marker.group())
        start = end
    return "".join(output) + text[start:], ""


def _visibility(s: Session, turn: str | None) -> dict:
    if s.metadata.get("mock_started_at") or s.session_type == "mock":
        return {"allowed": False}
    if s.metadata.get("review_queue"):
        info = s.metadata.get("practice_turns", {}).get(turn) if turn else None
        if not info or not any(
            a["key"] == info.get("key") for a in s.metadata["review_queue"]
        ):
            return {"allowed": False}
        return info
    return {"allowed": _can_show_trace(s)}


def _public_text(s: Session, turn: str | None, role: str, text: str) -> str:
    if role != "assistant":
        return text
    info = _visibility(s, turn)
    end = info.get("blind_prefix", 0) if info["allowed"] else len(text)
    return _VISUAL.sub("Diagram hidden during blind practice.", text[:end]) + text[end:]


def _serialize_session(session: Session) -> dict[str, Any]:
    meta = dict(session.metadata or {})
    blind_mode = bool(meta.get("blind_mode", False))
    item = current(session)
    if blind_mode or item:
        meta = {
            k: meta[k]
            for k in (
                "source",
                "study_date",
                "mode",
                "warmup_state",
                "daily",
                "mock_started_at",
                "mock_finished_at",
                "assisted",
                "mock_repeat",
                "debrief",
                "finished",
                "blind_mode",
                "time_budget_mins",
            )
            if k in meta
        }
        meta["current_pattern"] = None
    if item:
        meta["review_queue"] = [
            {k: v for k, v in x.items() if k != "quest_id"}
            for x in session.metadata.get("review_queue", [])
        ]
    return {
        "id": session.id,
        "user_id": session.user_id,
        "created_at": session.created_at.isoformat(),
        "updated_at": session.updated_at.isoformat(),
        "session_type": session.session_type,
        "current_pattern": None if blind_mode else session.current_pattern,
        "current_quest": item["key"] if item else session.current_quest,
        "server_time": datetime.now(UTC).isoformat(),
        "display_title": get_problem_name(session.current_quest)
        if session.current_quest
        else None,
        "mode": meta.get("mode", SessionMode.GREETING.value),
        "blind_mode": blind_mode,
        "time_budget_mins": meta.get("time_budget_mins"),
        "metadata": meta,
    }


def _format_sse(event: str, data: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(data, default=str)}\n\n"


async def _store_track(st: AppState, session: Session, source: str) -> None:
    """Give the coach the track that the learner selected on the screen."""
    track = {
        "source": source,
        # The coach has no "all" track. Fast Track comes first in both.
        "active_curriculum_mode": "fast_track" if source == "all" else source,
    }
    session.metadata |= track
    await st.db.update_session_metadata(session.id, track)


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
    for row in rows:
        meta = row["metadata"]
        if row["current_quest"]:
            row["display_title"] = get_problem_name(row["current_quest"])
        if meta.get("blind_mode") or meta.get("review_queue"):
            row.update(
                current_pattern=None,
                current_quest=None,
                metadata={"mode": meta.get("mode"), "blind_mode": True},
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
    if (
        payload.launch
        or payload.mode == "simulating"
        or (payload.mode == "reviewing" and payload.quest_id)
    ):
        assert agent.session.session
        return _serialize_session(await launch(st, agent.session.session, payload))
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
    await _store_track(st, session, payload.source)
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

    private = bool(session.metadata.get("blind_mode") or current(session))
    raw_msgs = await st.db.get_messages(session_id, limit=limit)
    messages: list[dict[str, Any]] = []
    visual_traces: list[dict[str, Any]] = []

    for msg in raw_msgs:
        if msg.role in ("user", "assistant"):
            messages.append(
                {
                    "id": msg.id,
                    "role": msg.role,
                    "content": _public_text(
                        session, msg.turn_id, msg.role, msg.content
                    ),
                    "attempt_key": _visibility(session, msg.turn_id).get("key"),
                    "visual_allowed": _visibility(session, msg.turn_id)["allowed"],
                    "thinking": None if private else msg.thinking,
                    "turn_id": msg.turn_id,
                    "created_at": msg.created_at.isoformat(),
                }
            )
        elif msg.role == "tool_call":
            if (
                _visibility(session, msg.turn_id)["allowed"]
                and msg.tool_name == "show_visual_trace"
                and msg.tool_args
            ):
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
            if private:
                continue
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
async def get_session_briefing(
    session_id: str, request: Request, source: str = "fast_track"
) -> dict:
    st = _state(request)
    agent = SDKCoachAgent(
        db=st.db,
        user_id=st.user_id,
        allow_browser=False,
        solutions_dir=st.solutions_dir,
    )
    if not await agent.session.resume_by_id(session_id):
        raise HTTPException(404, "Session unavailable")
    agent.sync_workflow_from_session()
    data = await agent.get_daily_briefing(source)
    for item in data["review_plan"]["items"]:
        item["quest_id"] = ref(st, source, item["quest_id"])
    if extra := data.get("extra_review"):
        data["extra_review"] = {
            "title": extra["title"],
            "quest_id": ref(st, source, extra["quest_id"]),
        }
    data["suggested_actions"] = []
    data["current_pattern"] = None
    data["current_quest"] = None
    if active := await active_daily(st):
        data["resume_target"] = {
            "id": active.id,
            "title": get_problem_name(active.current_quest or ""),
        }
        data["review_plan"]["items"] = []
        data["opening_message"] = "Your warm-up is saved. Continue where you left off."
    data["greeting"] = data["opening_message"]
    return data


@router.post("/{session_id}/warmup")
async def warmup(session_id: str, payload: Action, request: Request) -> dict:
    st = _state(request)
    async with st.session_lock(session_id):
        return _serialize_session(await advance(st, session_id, payload))


@router.post("/{session_id}/mock/finish")
async def debrief(session_id: str, request: Request) -> dict:
    st = _state(request)
    async with st.session_lock(session_id):
        return _serialize_session(await finish_mock(st, session_id))


@router.patch("/{session_id}/mode")
async def update_session_mode(
    session_id: str, payload: UpdateSessionModeRequest, request: Request
) -> dict:
    st = _state(request)
    lock = st.session_lock(session_id)
    async with lock:
        agent = await _load_agent_for_session(st, session_id)
        active = agent.session.session
        assert active
        if (
            payload.launch
            or payload.mode == "simulating"
            or (payload.mode == "reviewing" and payload.quest_id)
        ):
            return _serialize_session(await launch(st, active, payload))
        if current(active):
            raise AttemptConflictError("Start a new session to change mode.")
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

    private = bool(session.metadata.get("blind_mode") or current(session))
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
                "content": _public_text(session, turn_id, m.role, m.content),
                "thinking": None if private else m.thinking,
                "tool_name": m.tool_name,
                "created_at": m.created_at.isoformat(),
            }
            for m in msgs
            if not private or m.role in ("assistant", "user")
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
            s = agent.session.session
            assert s
            if turn_id in s.metadata.get("turn_statuses", {}) or s.metadata.get(
                "mock_finished_at"
            ):
                yield _format_sse(
                    "error",
                    {
                        "message": "Turn already received or interview finished. Reload this session."
                    },
                )
                return
            item = current(s)
            # Compare with the last selection, not with the coach's track: a track
            # that the learner asked the coach for stays until the selector moves.
            if (
                not item
                and "source" in payload.model_fields_set
                and payload.source != s.metadata.get("source")
            ):
                await _store_track(st, s, payload.source)
            tracked = bool(item and not s.metadata.get("mock_started_at"))
            if payload.attempt_key and (not item or item["key"] != payload.attempt_key):
                yield _format_sse(
                    "error", {"message": "Question changed. Reload to continue."}
                )
                return
            turns = s.metadata.get("practice_turns", {})
            if turn_id in turns:
                yield _format_sse(
                    "error", {"message": "Turn already received. Reload to continue."}
                )
                return
            if tracked and item:
                from ..services.practice import practice_activity, review

                command = payload.message.strip().lower().rstrip(" .?!")
                combined = command in {
                    "mark this as a miss and teach me",
                    "mark this as a miss and teach me again",
                    "mark as missed and teach me again",
                }
                grade = combined or command in {"mark as missed", "mark this as a miss"}
                if (
                    grade
                    and item["status"] == "pending"
                    and s.metadata.get("warmup_state") == "paused"
                ):
                    yield _format_sse("state_updated", {"review_paused": True})
                if (
                    grade
                    and item["status"] == "pending"
                    and s.metadata.get("warmup_state") == "active"
                ):
                    try:
                        saved = await review(
                            st.db,
                            st.user_id,
                            item["key"],
                            session_id=s.id,
                            success=False,
                            next_review_in_days=None,
                            key=item["key"],
                        )
                        if not saved:
                            raise AttemptConflictError("Review unavailable")
                        rep = {
                            "kind": "review",
                            "quest_id": _serialize_session(s)["current_quest"],
                            "title": item["title"],
                            "message": saved.message,
                            "next_review_date": saved.next_review_date,
                            "card": saved.card,
                        }
                        yield _format_sse("state_updated", {"rep_logged": rep})
                    except AttemptConflictError:
                        yield _format_sse("state_updated", {"review_error": True})
                if combined or command in {
                    "teach me again",
                    "teach me this again",
                    "can you teach me this again",
                    "can you teach me this again please",
                    "i forgot this, teach me again",
                    "i forgot it, teach me",
                    "explain from scratch",
                    "teach me from scratch",
                }:
                    await practice_activity(
                        st.db, s.id, item["key"], "relearn", turn_id
                    )
                    # The agent resumed while this item was still blind.
                    await agent.refresh_student_context()
            if (
                not agent.session.get_messages_for_llm()
                and not current(s)
                and s.metadata.get("mode") == "greeting"
            ):
                s.metadata["opening_message"] = (
                    await agent.get_daily_briefing(payload.source)
                )["opening_message"]
            blind_text = ""
            held = ""

            async def snapshot() -> dict:
                refreshed = await st.db.get_session(s.id)
                assert refreshed and item
                s.metadata = refreshed.metadata
                agent.workflow.state.metadata["blind_mode"] = s.metadata.get(
                    "blind_mode", False
                )
                allowed = _can_show_trace(s)
                turns[turn_id] = {
                    "key": item["key"],
                    "allowed": allowed,
                    "blind_prefix": len(blind_text.strip()),
                }
                await st.db.update_session_metadata(s.id, {"practice_turns": turns})
                s.metadata["practice_turns"] = turns
                return {
                    "turn_id": turn_id,
                    "practice": _serialize_session(s),
                    "workflow_state": {
                        "current_pattern": None,
                        "current_quest": item["key"],
                        "mode": s.metadata.get("mode"),
                    },
                    "version": 1,
                }

            if tracked:
                yield _format_sse("state_updated", await snapshot())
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
                    if tracked and ev.type == "text_delta" and not _can_show_trace(s):
                        # Stream normal prose immediately. Hold possible split fences until the boundary.
                        delta = str(ev.data.get("text", ""))
                        blind_text += delta
                        visible, held = _blind_chunk(held + delta)
                        if visible:
                            yield _format_sse("text_delta", {"text": visible})
                        continue
                    if held and ev.type in {"state_updated", "done", "error"}:
                        visible, held = _blind_chunk(held, final=True)
                        yield _format_sse("text_delta", {"text": visible})
                    if ev.type == "visual_trace":
                        if _can_show_trace(s):
                            with contextlib.suppress(ValidationError):
                                trace = VisualTraceInput.model_validate(ev.data)
                                yield _format_sse(
                                    ev.type, trace.model_dump(by_alias=True)
                                )
                        continue
                    if current(s):
                        if ev.type == "tool_result" and not s.metadata.get(
                            "mock_started_at"
                        ):
                            safe = {
                                "get_dashboard": {
                                    "current_quest": {
                                        "pattern_id": None,
                                        "pattern_name": None,
                                    },
                                    "weak_patterns": [],
                                },
                                "review_code": {"pattern": None, "hints": {}},
                            }
                            if ev.data["name"] in safe:
                                yield _format_sse(
                                    ev.type,
                                    {
                                        "name": ev.data["name"],
                                        "success": ev.data["success"],
                                        "data": safe[ev.data["name"]],
                                    },
                                )
                        if ev.type.startswith(("tool", "thinking")):
                            continue
                        if ev.type == "state_updated":
                            if tracked:
                                ev.data.update(await snapshot())
                            ev.data["workflow_state"] = {
                                "mode": s.metadata.get("mode"),
                                "current_pattern": None,
                                "current_quest": _serialize_session(s)["current_quest"],
                            }
                            for rep in ev.data.get("reps_logged", []):
                                rep["quest_id"] = _serialize_session(s)["current_quest"]
                                rep.pop("pattern_progress", None)
                        elif ev.type not in ("text_delta", "turn_start", "error"):
                            yield _format_sse(
                                ev.type,
                                {
                                    "turn_id": turn_id,
                                    "workflow_state": {"current_pattern": None},
                                },
                            )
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
        await st.db.update_session_metadata(session_id, {"finished": True})
        return await extract_session_takeaways(st.db, st.user_id, session_id)
