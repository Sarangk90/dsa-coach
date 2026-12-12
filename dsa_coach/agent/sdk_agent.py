"""Core AI coaching agent for DSA Coach.

Handles tool orchestration loop, extended thinking with signature replay,
workflow state management, and optional MCP Obsidian integration.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import uuid
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..ai.client import PREFERRED_PROVIDER, LLMConfig, LLMResponse, TokenUsage
from ..ai.prompts import build_student_context, get_agent_system_blocks
from ..ai.skill_router import select_skills
from ..ai.tracing import traced_turn
from ..storage.db import Database
from ..storage.models import Session
from ..tools.registry import ToolRegistry, ToolResult
from .session import SessionManager
from .workflows import SessionMode, WorkflowManager, WorkflowState


@dataclass
class AgentStreamEvent:
    """Typed streaming event yielded by ``SDKCoachAgent.run_stream``."""

    type: str
    data: dict[str, Any] = field(default_factory=dict)


@dataclass
class SDKAgentResponse:
    """Response from the coaching agent to the user."""

    content: str
    tool_calls_made: list[dict] = field(default_factory=list)
    tool_errors: list[dict] = field(default_factory=list)
    state_updated: bool = False
    error: str | None = None
    token_usage: TokenUsage | None = None
    workflow_state: WorkflowState | None = None


class SDKCoachAgent:
    """AI-powered DSA coaching agent.

    Orchestrates consolidated workflow tools, workflow state transitions,
    extended thinking replay, and optional MCP tools.
    """

    def __init__(
        self,
        db: Database,
        user_id: str = "default",
        max_tool_iterations: int = 5,
        allow_browser: bool = False,
        solutions_dir: Path | None = None,
    ):
        self.db = db
        self.user_id = user_id
        self.max_tool_iterations = max_tool_iterations
        self.allow_browser = allow_browser
        self.solutions_dir = solutions_dir

        self.tools = ToolRegistry()
        self.session = SessionManager(db, user_id)
        self.workflow = WorkflowManager()

        self._dashboard_state: dict | None = None
        self._student_context: str | None = None
        self._has_friction: bool = False
        self._latest_user_message: str = ""
        self._token_usage: TokenUsage | None = None

    async def initialize(self, *, session_id: str | None = None) -> None:
        """Initialize the agent, starting a fresh session or resuming ``session_id``."""
        if session_id:
            resumed = await self.session.resume_by_id(session_id)
            if resumed is None:
                await self.session.start_or_resume()
        else:
            await self.session.start_or_resume()

        await self._refresh_student_context()

        # Initialize token usage tracking
        context_limit = 200_000 if PREFERRED_PROVIDER == "anthropic" else 128_000
        self._token_usage = TokenUsage(context_limit=context_limit)

        # Restore workflow state from active session metadata if available
        self.sync_workflow_from_session()

    async def resume_session(self, session_id: str) -> Session | None:
        """Resume an existing session by ID and synchronize workflow & context."""
        resumed = await self.session.resume_by_id(session_id)
        if resumed is None:
            return None
        if self._token_usage is None:
            context_limit = 200_000 if PREFERRED_PROVIDER == "anthropic" else 128_000
            self._token_usage = TokenUsage(context_limit=context_limit)
        self.sync_workflow_from_session()
        await self._refresh_student_context()
        return resumed

    async def set_mode(
        self,
        mode: SessionMode,
        *,
        pattern_id: str | None = None,
        quest_id: str | None = None,
        blind_mode: bool | None = None,
        time_budget_mins: int | None = None,
    ) -> WorkflowState:
        """Explicitly transition session workflow mode, focus, blind mode, and time budget."""
        self.workflow.transition_to(mode)
        if pattern_id is not None:
            self.workflow.state.current_pattern = pattern_id
        if quest_id is not None:
            self.workflow.state.current_quest = quest_id
        if blind_mode is not None:
            self.workflow.state.metadata["blind_mode"] = blind_mode
        if time_budget_mins is not None:
            self.workflow.state.metadata["time_budget_mins"] = time_budget_mins

        active = getattr(self.session, "session", None)
        if active is not None:
            session_type_map = {
                SessionMode.GREETING: "general",
                SessionMode.LEARNING: "learn",
                SessionMode.PRACTICING: "practice",
                SessionMode.REVIEWING: "review",
                SessionMode.SIMULATING: "mock",
            }
            if hasattr(self.db, "update_session_focus"):
                refreshed = await self.db.update_session_focus(
                    active.id,
                    current_pattern=(
                        pattern_id if pattern_id is not None else active.current_pattern
                    ),
                    current_quest=(
                        quest_id if quest_id is not None else active.current_quest
                    ),
                    session_type=session_type_map.get(mode, active.session_type),
                )
                if refreshed is not None:
                    self.session._current_session = refreshed  # noqa: SLF001

            patch = dict(self.workflow.state.to_dict())
            if blind_mode is not None:
                patch["blind_mode"] = blind_mode
            if time_budget_mins is not None:
                patch["time_budget_mins"] = time_budget_mins
            await self._persist_workflow_state(extra_patch=patch)

        await self._refresh_student_context()
        return self.workflow.state

    def sync_workflow_from_session(self) -> None:
        """Restore workflow state from the currently active session's metadata."""
        active = getattr(self.session, "session", None)
        if active and active.metadata:
            with contextlib.suppress(Exception):
                self.workflow.state = WorkflowState.from_dict(active.metadata)
        else:
            self.workflow.state = WorkflowState()

    async def close(self) -> None:
        """Clean up external agent resources."""
        return

    async def refresh_student_context(self) -> None:
        """Refresh the comprehensive student context for system prompt."""
        await self._refresh_student_context()

    def _is_blind_mode(self) -> bool:
        """Return True when the active session or workflow state has Blind Mode enabled."""
        active = getattr(self.session, "session", None)
        return bool(
            (active and (active.metadata or {}).get("blind_mode"))
            or self.workflow.state.metadata.get("blind_mode")
        )

    def _public_workflow_dict(self) -> dict[str, Any]:
        """Serialize workflow state for external events, masking pattern in Blind Mode."""
        wf = dict(self.workflow.state.to_dict())
        if self._is_blind_mode():
            wf["current_pattern"] = None
        return wf

    def _active_session_id(self) -> str | None:
        """Return the active session ID if a session is loaded."""
        active = getattr(self.session, "session", None)
        return active.id if active else None

    async def _refresh_student_context(self) -> None:
        """Refresh the comprehensive student context and friction signals for skill routing."""
        try:
            self._student_context = await build_student_context(
                self.db, self.user_id, session_id=self._active_session_id()
            )
            struggling = await self.db.get_struggling_concepts(self.user_id)
            recurring = await self.db.get_recurring_mistake_types(self.user_id)
            self._has_friction = bool(struggling or recurring)
        except Exception:
            self._student_context = None
            self._has_friction = False

    async def refresh_dashboard(self) -> None:
        """Refresh the dashboard state for context."""
        await self._refresh_dashboard()

    async def _refresh_dashboard(self) -> None:
        """Refresh the dashboard state for context."""
        from ..tools.consolidated import get_dashboard

        result = await get_dashboard(
            self.db, self.user_id, session_id=self._active_session_id()
        )
        if result.success:
            self._dashboard_state = result.data

    async def _persist_workflow_state(
        self, extra_patch: dict[str, Any] | None = None
    ) -> None:
        """Merge current workflow state into the active session's metadata.

        Uses targeted ``update_session_metadata`` when available so stale in-memory
        ``current_quest`` / ``current_pattern`` fields never overwrite tool updates
        like ``start_quest``.
        """
        try:
            target = getattr(self.session, "session", None)
            if target is None:
                target = await self.db.get_latest_session(self.user_id)
            if target:
                patch = dict(self.workflow.state.to_dict())
                if extra_patch:
                    patch.update(extra_patch)
                if hasattr(self.db, "update_session_metadata"):
                    updated = await self.db.update_session_metadata(target.id, patch)
                    if updated is not None:
                        target.metadata = updated.metadata
                        target.current_pattern = updated.current_pattern
                        target.current_quest = updated.current_quest
                        target.session_type = updated.session_type
                else:
                    merged = dict(target.metadata or {})
                    merged.update(patch)
                    target.metadata = merged
                    await self.db.update_session(target)
        except Exception:
            pass  # Don't fail on state persistence

    def _time_budget_mins(self) -> int | None:
        active = getattr(self.session, "session", None)
        raw = (
            (active.metadata or {}).get("time_budget_mins") if active else None
        ) or self.workflow.state.metadata.get("time_budget_mins")
        return int(raw) if isinstance(raw, int) else None

    def get_active_skills(self) -> list[str]:
        """Select modular coaching skills for the current session state."""
        return select_skills(
            mode=self.workflow.state.mode,
            blind_mode=self._is_blind_mode(),
            time_budget_mins=self._time_budget_mins(),
            has_friction=self._has_friction,
            user_message=self._latest_user_message,
        )

    def get_system_prompt(self) -> list[dict]:
        """Get the system prompt as cache_control-tagged blocks with active skills & context."""
        return get_agent_system_blocks(
            dashboard_state=self._dashboard_state,
            student_context=self._student_context,
            active_skills=self.get_active_skills(),
        )

    def get_tools_for_llm(self) -> list[dict]:
        """Get mode-aligned tool definitions for the active workflow state."""
        allowed = self.workflow.get_available_tools()
        all_tools = self.tools.to_anthropic_tools()
        scoped = [t for t in all_tools if t["name"] in allowed]
        return scoped or all_tools

    async def run(
        self,
        user_message: str,
        on_reasoning: Callable[[str], None] | None = None,
    ) -> SDKAgentResponse:
        """
        Process a user message and return a response.

        Wraps the whole turn in a Langfuse trace (a no-op if tracing isn't
        configured) so every LLM generation made while handling this message
        is grouped under one trace, tagged with `user_id`/`session_id` for
        the Langfuse Sessions view.

        Args:
            user_message: The user's input
            on_reasoning: Optional callback to show reasoning text

        Returns:
            SDKAgentResponse with content and metadata
        """
        current_session = getattr(self.session, "session", None)
        session_id = current_session.id if current_session else None
        with traced_turn(
            name="coach-turn",
            user_id=self.user_id,
            session_id=session_id,
            tags=[self.workflow.state.mode.value],
        ):
            return await self._run_turn(user_message, on_reasoning)

    async def _run_turn(
        self,
        user_message: str,
        on_reasoning: Callable[[str], None] | None = None,
    ) -> SDKAgentResponse:
        """Process a user message using the existing tool-orchestration loop."""
        # Increment message count
        self.workflow.increment_message_count()

        # Record user message
        await self.session.add_user_message(user_message)

        # Build messages for LLM (handles thinking block formatting)
        messages = self.session.get_messages_for_llm()

        # Get LLM response using existing infrastructure
        from ..ai.client import (
            format_tool_result_for_anthropic,
            get_ai_response_with_tools,
        )

        # Thinking stays enabled; session formatting handles replay requirements.
        try:
            response = await get_ai_response_with_tools(
                messages=messages,
                system_prompt=self.get_system_prompt(),
                tools=self.get_tools_for_llm(),
                # enable_thinking=None uses default (THINKING_BUDGET)
            )
        except Exception as e:
            return SDKAgentResponse(
                content="I'm having trouble connecting to the AI service. Please check your API keys.",
                error=str(e),
                token_usage=self._token_usage,
                workflow_state=self.workflow.state,
            )

        # Update token usage
        if self._token_usage:
            self._token_usage.set_from_response(response)

        # Handle tool calls
        tool_calls_made = []
        all_tool_errors = []
        iterations = 0

        # Surface extended thinking content (Anthropic only)
        if response.thinking and on_reasoning:
            on_reasoning(response.thinking)

        if response.has_tool_calls and response.content and on_reasoning:
            on_reasoning(response.content)

        while response.has_tool_calls and iterations < self.max_tool_iterations:
            iterations += 1

            # Execute tool calls with workflow hooks
            tool_results, tool_errors = await self._execute_tool_calls_with_hooks(
                response.tool_calls
            )
            tool_calls_made.extend(
                [{"name": tc.name, "args": tc.arguments} for tc in response.tool_calls]
            )
            all_tool_errors.extend(tool_errors)

            # Build messages with tool results
            # Include thinking block WITH signature for proper replay
            assistant_content = []
            if response.thinking and response.thinking_signature:
                assistant_content.append(
                    {
                        "type": "thinking",
                        "thinking": response.thinking,
                        "signature": response.thinking_signature,
                    }
                )
            if response.content:
                assistant_content.append({"type": "text", "text": response.content})
            for tc in response.tool_calls:
                assistant_content.append(
                    {
                        "type": "tool_use",
                        "id": tc.id,
                        "name": tc.name,
                        "input": tc.arguments,
                    }
                )

            messages.append({"role": "assistant", "content": assistant_content})
            tool_result_content = format_tool_result_for_anthropic(tool_results)
            messages.append({"role": "user", "content": tool_result_content})

            # Get next LLM response - KEEP thinking enabled (we have proper signatures now)
            try:
                response = await get_ai_response_with_tools(
                    messages=messages,
                    system_prompt=self.get_system_prompt(),
                    tools=self.get_tools_for_llm(),
                    # enable_thinking=None uses default (THINKING_BUDGET)
                )
            except Exception as e:
                return SDKAgentResponse(
                    content="An error occurred while processing. Please try again.",
                    tool_calls_made=tool_calls_made,
                    error=str(e),
                    token_usage=self._token_usage,
                    workflow_state=self.workflow.state,
                )

            if self._token_usage:
                self._token_usage.set_from_response(response)

            # Surface extended thinking content (Anthropic only)
            if response.thinking and on_reasoning:
                on_reasoning(response.thinking)

            if response.has_tool_calls and response.content and on_reasoning:
                on_reasoning(response.content)

        # Record final assistant response (with thinking + signature for replay)
        if response.content:
            await self.session.add_assistant_message(
                response.content,
                thinking=response.thinking,
                thinking_signature=response.thinking_signature,
            )

        # Refresh student context after tool calls
        if tool_calls_made:
            await self._refresh_student_context()

        content = response.content
        if not content and tool_calls_made:
            content = "I've updated your progress. What would you like to do next?"

        return SDKAgentResponse(
            content=content,
            tool_calls_made=tool_calls_made,
            tool_errors=all_tool_errors,
            state_updated=bool(tool_calls_made),
            token_usage=self._token_usage,
            workflow_state=self.workflow.state,
        )

    async def _set_turn_status(self, turn_id: str, status: str) -> None:
        """Persist turn status in session metadata for disconnect recovery."""
        active = getattr(self.session, "session", None)
        if active is None or not hasattr(self.db, "update_session_metadata"):
            return
        turn_statuses = dict((active.metadata or {}).get("turn_statuses") or {})
        turn_statuses[turn_id] = status
        # Keep only the most recent 50 turn statuses in metadata.
        if len(turn_statuses) > 50:
            for old_key in list(turn_statuses.keys())[:-50]:
                del turn_statuses[old_key]
        updated = await self.db.update_session_metadata(
            active.id, {"turn_statuses": turn_statuses}
        )
        if updated is not None:
            active.metadata = updated.metadata

    async def run_stream(
        self,
        user_message: str,
        *,
        turn_id: str | None = None,
        config: LLMConfig | None = None,
        cancel_event: asyncio.Event | None = None,
    ) -> AsyncIterator[AgentStreamEvent]:
        """Stream a coaching turn with incremental thinking/text deltas and tool events."""
        from ..ai.client import (
            format_tool_result_for_anthropic,
            stream_ai_response_with_tools,
        )

        resolved_turn_id = turn_id or str(uuid.uuid4())
        current_session = getattr(self.session, "session", None)
        session_id = current_session.id if current_session else None

        yield AgentStreamEvent(
            type="turn_start",
            data={"turn_id": resolved_turn_id, "session_id": session_id},
        )

        self._latest_user_message = user_message
        self.workflow.increment_message_count()
        # If this is the first user reply on a proactive greeting session, persist
        # the Coach's instant opening as Turn 0 so the LLM sees what it offered.
        if (
            current_session is not None
            and not self.session.get_messages_for_llm()
            and isinstance((current_session.metadata or {}).get("opening_message"), str)
            and current_session.metadata["opening_message"].strip()
        ):
            await self.session.add_assistant_message(
                current_session.metadata["opening_message"],
                turn_id=f"{resolved_turn_id}-opening",
            )
        await self.session.add_user_message(user_message, turn_id=resolved_turn_id)
        await self._set_turn_status(resolved_turn_id, "in_progress")

        messages = self.session.get_messages_for_llm()
        tool_calls_made: list[dict[str, Any]] = []
        all_tool_errors: list[dict[str, Any]] = []
        accumulated_text = ""
        turn_text_parts: list[str] = []

        async def _persist_cancelled() -> None:
            if accumulated_text.strip():
                with contextlib.suppress(Exception):
                    await self.session.add_assistant_message(
                        accumulated_text + "\n\n_(Response stopped)_",
                        turn_id=resolved_turn_id,
                    )
            with contextlib.suppress(Exception):
                await self._set_turn_status(resolved_turn_id, "cancelled")

        with traced_turn(
            name="coach-turn-stream",
            user_id=self.user_id,
            session_id=session_id,
            tags=[self.workflow.state.mode.value],
        ):
            try:
                iterations = 0
                final_response: LLMResponse | None = None

                while True:
                    iteration_text = ""
                    inserted_separator = False
                    response: LLMResponse | None = None

                    async for chunk in stream_ai_response_with_tools(
                        messages=messages,
                        system_prompt=self.get_system_prompt(),
                        tools=self.get_tools_for_llm(),
                        config=config,
                    ):
                        if cancel_event is not None and cancel_event.is_set():
                            await _persist_cancelled()
                            return
                        if chunk.type == "thinking_delta":
                            yield AgentStreamEvent(
                                type="thinking_delta", data={"text": chunk.text}
                            )
                        elif chunk.type == "text_delta":
                            if (
                                not inserted_separator
                                and turn_text_parts
                                and chunk.text
                            ):
                                inserted_separator = True
                                accumulated_text += "\n\n"
                                yield AgentStreamEvent(
                                    type="text_delta", data={"text": "\n\n"}
                                )
                            iteration_text += chunk.text
                            accumulated_text += chunk.text
                            yield AgentStreamEvent(
                                type="text_delta", data={"text": chunk.text}
                            )
                        elif chunk.type == "response_complete":
                            response = chunk.response
                        if cancel_event is not None and cancel_event.is_set():
                            await _persist_cancelled()
                            return

                    if response is None:
                        raise RuntimeError("LLM stream ended without a final response")

                    final_response = response
                    if self._token_usage:
                        self._token_usage.set_from_response(response)

                    iter_content = (response.content or iteration_text).strip()
                    if iter_content:
                        turn_text_parts.append(iter_content)

                    if (
                        not response.has_tool_calls
                        or iterations >= self.max_tool_iterations
                    ):
                        break

                    iterations += 1
                    for tc in response.tool_calls:
                        yield AgentStreamEvent(
                            type="tool_start",
                            data={"id": tc.id, "name": tc.name, "args": tc.arguments},
                        )

                    (
                        tool_results,
                        tool_errors,
                        raw_results,
                    ) = await self._execute_tool_calls_with_hooks_detailed(
                        response.tool_calls, turn_id=resolved_turn_id
                    )
                    # Refresh student context immediately so subsequent tool iterations see mutations.
                    await self._refresh_student_context()

                    tool_calls_made.extend(
                        [
                            {"id": tc.id, "name": tc.name, "args": tc.arguments}
                            for tc in response.tool_calls
                        ]
                    )
                    all_tool_errors.extend(tool_errors)

                    rep_logged: dict[str, Any] | None = None
                    open_workbench = False
                    for tc, raw_res in zip(
                        response.tool_calls, raw_results, strict=False
                    ):
                        yield AgentStreamEvent(
                            type="tool_result",
                            data={
                                "id": tc.id,
                                "name": tc.name,
                                "success": raw_res.success,
                                "data": raw_res.data,
                                "error": raw_res.error,
                            },
                        )
                        if (
                            tc.name in ("start_quest", "manage_solution")
                            and raw_res.success
                        ):
                            open_workbench = True
                        if (
                            tc.name == "show_visual_trace"
                            and raw_res.success
                            and isinstance(raw_res.data, dict)
                        ):
                            yield AgentStreamEvent(
                                type="visual_trace", data=raw_res.data
                            )
                        if (
                            tc.name in ("record_review", "complete_quest")
                            and raw_res.success
                            and isinstance(raw_res.data, dict)
                        ):
                            from ..curriculum import get_problem_name

                            rqid = str(
                                raw_res.data.get("quest_id")
                                or tc.arguments.get("quest_id")
                                or ""
                            )
                            rep_logged = {
                                "kind": "review"
                                if tc.name == "record_review"
                                else "solve",
                                "quest_id": rqid,
                                "title": str(
                                    raw_res.data.get("title") or get_problem_name(rqid)
                                ),
                                "next_review_date": raw_res.data.get(
                                    "next_review_date"
                                ),
                                "memory_summary": raw_res.data.get("memory_summary")
                                or "",
                                "pattern_progress": raw_res.data.get(
                                    "pattern_progress"
                                ),
                            }

                    state_payload: dict[str, Any] = {
                        "workflow_state": self._public_workflow_dict(),
                        "tools": [tc.name for tc in response.tool_calls],
                    }
                    if open_workbench:
                        state_payload["open_workbench"] = True
                    if rep_logged is not None:
                        state_payload["rep_logged"] = rep_logged
                    yield AgentStreamEvent(type="state_updated", data=state_payload)

                    assistant_content: list[dict[str, Any]] = []
                    if response.thinking and response.thinking_signature:
                        assistant_content.append(
                            {
                                "type": "thinking",
                                "thinking": response.thinking,
                                "signature": response.thinking_signature,
                            }
                        )
                    if response.content:
                        assistant_content.append(
                            {"type": "text", "text": response.content}
                        )
                    for tc in response.tool_calls:
                        assistant_content.append(
                            {
                                "type": "tool_use",
                                "id": tc.id,
                                "name": tc.name,
                                "input": tc.arguments,
                            }
                        )
                    messages.append({"role": "assistant", "content": assistant_content})
                    messages.append(
                        {
                            "role": "user",
                            "content": format_tool_result_for_anthropic(tool_results),
                        }
                    )

                final_text = "\n\n".join(turn_text_parts)
                if not final_text and tool_calls_made:
                    final_text = (
                        "I've updated your progress. What would you like to do next?"
                    )
                    yield AgentStreamEvent(type="text_delta", data={"text": final_text})

                if final_text:
                    await self.session.add_assistant_message(
                        final_text,
                        thinking=(final_response.thinking if final_response else None),
                        thinking_signature=(
                            final_response.thinking_signature
                            if final_response
                            else None
                        ),
                        turn_id=resolved_turn_id,
                    )

                if tool_calls_made:
                    await self._refresh_student_context()

                await self._set_turn_status(resolved_turn_id, "completed")
                yield AgentStreamEvent(
                    type="done",
                    data={
                        "turn_id": resolved_turn_id,
                        "content": final_text,
                        "tool_calls_made": tool_calls_made,
                        "tool_errors": all_tool_errors,
                        "state_updated": bool(tool_calls_made),
                        "workflow_state": self._public_workflow_dict(),
                        "token_usage": {
                            "input_tokens": self._token_usage.input_tokens,
                            "output_tokens": self._token_usage.output_tokens,
                            "cache_read_tokens": self._token_usage.cache_read_tokens,
                            "cache_creation_tokens": (
                                self._token_usage.cache_creation_tokens
                            ),
                            "context_limit": self._token_usage.context_limit,
                            "percentage_used": round(
                                self._token_usage.percentage_used, 1
                            ),
                        }
                        if self._token_usage
                        else None,
                    },
                )
            except asyncio.CancelledError:
                if accumulated_text.strip():
                    with contextlib.suppress(Exception):
                        await self.session.add_assistant_message(
                            accumulated_text + "\n\n_(Response stopped)_",
                            turn_id=resolved_turn_id,
                        )
                with contextlib.suppress(Exception):
                    await self._set_turn_status(resolved_turn_id, "cancelled")
                raise
            except Exception as e:
                with contextlib.suppress(Exception):
                    await self._set_turn_status(resolved_turn_id, "failed")
                yield AgentStreamEvent(
                    type="error",
                    data={"turn_id": resolved_turn_id, "message": str(e)},
                )

    async def _execute_tool_calls_with_hooks(
        self, tool_calls: list, *, turn_id: str | None = None
    ) -> tuple[list, list[dict]]:
        """Execute tool calls with workflow hooks."""
        (
            results,
            errors_for_ui,
            _raw,
        ) = await self._execute_tool_calls_with_hooks_detailed(
            tool_calls, turn_id=turn_id
        )
        return results, errors_for_ui

    async def _execute_tool_calls_with_hooks_detailed(
        self, tool_calls: list, *, turn_id: str | None = None
    ) -> tuple[list, list[dict], list[ToolResult]]:
        """Execute tool calls with workflow hooks and return raw ToolResults too."""
        from ..ai.client import ToolResult as LLMToolResult

        results = []
        errors_for_ui = []
        raw_results: list[ToolResult] = []

        for tc in tool_calls:
            if isinstance(self.session, SessionManager):
                await self.session.add_tool_call(
                    tc.name, tc.arguments, tool_use_id=tc.id, turn_id=turn_id
                )
            else:
                await self.session.add_tool_call(tc.name, tc.arguments)

            kwargs = {
                **tc.arguments,
                "db": self.db,
                "user_id": self.user_id,
                "session_id": self._active_session_id(),
                "allow_browser": self.allow_browser,
                "solutions_dir": self.solutions_dir,
                "blind_mode": self._is_blind_mode(),
            }

            try:
                result = await self.tools.execute(tc.name, **kwargs)
                raw_results.append(result)

                # Format result for LLM
                if result.success:
                    if result.data is not None:
                        content = json.dumps(result.data, indent=2, default=str)
                    else:
                        content = result.message or "Success"
                else:
                    content = f"Error: {result.error or result.message}"
                    errors_for_ui.append(
                        {
                            "tool": tc.name,
                            "error": result.error or result.message or "Unknown error",
                        }
                    )

                results.append(
                    LLMToolResult(
                        tool_use_id=tc.id,
                        content=content,
                        is_error=not result.success,
                    )
                )

                if isinstance(self.session, SessionManager):
                    await self.session.add_tool_result(
                        tc.name,
                        content,
                        is_error=not result.success,
                        tool_use_id=tc.id,
                        turn_id=turn_id,
                    )
                else:
                    await self.session.add_tool_result(
                        tc.name, content, is_error=not result.success
                    )

                # === WORKFLOW HOOK: Update state based on tool ===
                await self._apply_workflow_hook(tc.name, result)

            except Exception as e:
                error_msg = f"Tool execution failed: {str(e)}"
                errors_for_ui.append({"tool": tc.name, "error": str(e)})
                raw_results.append(ToolResult(success=False, error=error_msg))
                results.append(
                    LLMToolResult(
                        tool_use_id=tc.id,
                        content=error_msg,
                        is_error=True,
                    )
                )
                if isinstance(self.session, SessionManager):
                    await self.session.add_tool_result(
                        tc.name,
                        error_msg,
                        is_error=True,
                        tool_use_id=tc.id,
                        turn_id=turn_id,
                    )
                else:
                    await self.session.add_tool_result(
                        tc.name, error_msg, is_error=True
                    )

        return results, errors_for_ui, raw_results

    async def _apply_workflow_hook(self, tool_name: str, result: ToolResult) -> None:
        """Apply workflow state changes based on tool execution."""
        if not result.success or not result.data:
            return

        data = result.data

        if tool_name == "start_quest":
            qid = str(data.get("quest_id") or "")
            existing = (
                await self.db.get_quest_completion(self.user_id, qid)
                if qid and hasattr(self.db, "get_quest_completion")
                else None
            )
            self.workflow.start_quest(
                quest_id=qid,
                pattern_id=data.get("pattern_id") or None,
                progress=0,
                is_review=existing is not None,
            )

        elif tool_name == "complete_quest":
            self.workflow.complete_quest()

        elif tool_name == "diagnose_understanding":
            self.workflow.start_learning(
                pattern_id=data.get("pattern_id", ""),
                progress=0,
            )

        elif tool_name == "get_progress_summary":
            due_count = data.get("due_reviews_count", 0)
            if due_count > 0 and self.workflow.state.mode == SessionMode.GREETING:
                self.workflow.start_review()

        # Persist workflow state
        await self._persist_workflow_state()

    async def get_greeting(self) -> str:
        """Get a contextual greeting for a new session."""
        await self._refresh_dashboard()

        if not self._dashboard_state:
            return "Welcome to DSA Coach! What would you like to work on today?"

        data = self._dashboard_state
        profile = data.get("profile", {})
        alerts = data.get("alerts", [])
        current = data.get("current_quest")

        greeting_parts = []

        name = profile.get("name", "there")
        blind_mode = bool(
            (
                getattr(self.session, "session", None)
                and self.session.session.metadata.get("blind_mode")
            )
            or self.workflow.state.metadata.get("blind_mode")
        )

        greeting_parts.append(f"Hey {name}! Ready to level up?")

        if current:
            if blind_mode:
                greeting_parts.append(
                    f"You were working on '{current['title']}' in Blind Mode. "
                    "Want to continue?"
                )
            else:
                greeting_parts.append(
                    f"You were working on '{current['title']}' ({current['pattern_name']}). "
                    "Want to continue?"
                )

        for alert in alerts[:2]:
            if alert["type"] == "review":
                greeting_parts.append(f"Note: {alert['message']}")

        if not current and not alerts:
            weak_patterns = data.get("weak_patterns", [])
            if weak_patterns and not blind_mode:
                weak = weak_patterns[0]
                greeting_parts.append(
                    f"Based on your progress, I'd suggest focusing on {weak['pattern_name']} "
                    f"(currently at {weak['progress']}% progress)."
                )
            else:
                greeting_parts.append("What pattern would you like to focus on today?")

        return " ".join(greeting_parts)

    @staticmethod
    def _format_title_list(titles: list[str]) -> str:
        if not titles:
            return ""
        bolded = [f"**{t}**" for t in titles]
        if len(bolded) == 1:
            return bolded[0]
        if len(bolded) == 2:
            return f"{bolded[0]} and {bolded[1]}"
        return f"{', '.join(bolded[:-1])}, and {bolded[-1]}"

    async def get_daily_briefing(self) -> dict[str, Any]:
        """Return a structured, zero-LLM-cost proactive opening briefing for the browser UI."""
        from ..curriculum import get_problem_name
        from ..services.dashboard_service import get_dashboard_summary

        await self._refresh_dashboard()
        data = self._dashboard_state or {}
        due_reviews = await self.db.get_due_reviews(self.user_id)
        greeting = await self.get_greeting()

        dash_summary = await get_dashboard_summary(
            self.db, user_id=self.user_id, source="fast_track", daily_cap=3
        )
        review_plan = dash_summary.get("smart_review_plan") or {
            "mode": "fresh_ahead",
            "items": [],
        }
        days_away = dash_summary.get("stats", {}).get("days_since_last_practice")
        plan_items: list[dict[str, Any]] = list(review_plan.get("items") or [])
        plan_titles = [str(it["title"]) for it in plan_items if it.get("title")]

        # Detect unfinished quest from the most recent non-empty session (not yet solved).
        unfinished_title: str | None = None
        recent_sessions = await self.db.list_sessions(
            self.user_id, limit=5, include_empty=False
        )
        for rs in recent_sessions:
            q = rs.get("current_quest")
            if q:
                comp = await self.db.get_quest_completion(self.user_id, q)
                if comp is None:
                    unfinished_title = get_problem_name(q)
                break

        # Compose a warm, titles-only (no pattern names!) proactive Turn-1 Coach message.
        plan_mode = review_plan.get("mode", "fresh_ahead")
        if unfinished_title:
            opening_message = (
                f"Welcome back! Last time you were partway through **{unfinished_title}**. "
                "Want to pick up where we left off"
                + (
                    f", or start with a quick blind recall on {self._format_title_list(plan_titles[:2])}?"
                    if plan_titles
                    else ", or work on something else today?"
                )
            )
        elif plan_mode == "yesterday" and plan_titles:
            when = review_plan.get("time_phrase") or "yesterday"
            noun = "problem" if len(plan_titles) == 1 else "things"
            opening_message = (
                f"Welcome back! {when.capitalize()} we worked on {self._format_title_list(plan_titles)}. "
                f"Want to do a quick blind recall on {'it' if len(plan_titles) == 1 else f'those {len(plan_titles)} {noun}'} "
                f"starting with **{plan_titles[0]}**, or jump into something else?"
            )
        elif plan_mode == "rusty_pattern" and plan_titles:
            gap_note = (
                f"It's been {days_away} days, so a few patterns have gone rusty — completely normal, "
                "relearning clicks back fast."
                if isinstance(days_away, int) and days_away >= 7
                else "A few patterns have gone rusty — totally normal, relearning clicks back fast."
            )
            opening_message = (
                f"Welcome back! {gap_note} To reload one mental model cleanly without jumping around, "
                f"here are {len(plan_titles)} related warm-ups: {self._format_title_list(plan_titles)}. "
                f"Ready to start with **{plan_titles[0]}**, or want to pick another direction?"
            )
        elif plan_mode == "fading_interleaved" and plan_titles:
            opening_message = (
                f"Welcome back! {self._format_title_list(plan_titles)} "
                f"{'is' if len(plan_titles) == 1 else 'are'} in the sweet spot to refresh before fading. "
                f"Want to run a quick blind recall starting with **{plan_titles[0]}**, or build something new?"
            )
        else:
            next_up = dash_summary.get("next_up")
            if next_up and next_up.get("title"):
                opening_message = (
                    f"You're all caught up on reviews! Ready to work on **{next_up['title']}**, "
                    "learn a pattern from scratch, or run a mock interview?"
                )
            else:
                opening_message = (
                    "Ready when you are! Tell me what you feel like doing — a quick blind review, "
                    "learning a pattern deeply, or a timed mock interview."
                )

        # Persist opening_message in session metadata (only while session is empty) so
        # the very first user reply automatically seeds it as Turn 0 for the LLM.
        active = getattr(self.session, "session", None)
        if active is not None and not self.session.get_messages_for_llm():
            with contextlib.suppress(Exception):
                updated = await self.db.update_session_metadata(
                    active.id, {"opening_message": opening_message}
                )
                if updated is not None:
                    active.metadata = updated.metadata

        blind_mode = bool(
            (
                getattr(self.session, "session", None)
                and self.session.session.metadata.get("blind_mode")
            )
            or self.workflow.state.metadata.get("blind_mode")
        )

        suggested_actions: list[dict[str, Any]] = []
        if plan_titles:
            suggested_actions.append(
                {
                    "id": "daily_review",
                    "label": f"Review {plan_titles[0]}"
                    if len(plan_titles) == 1
                    else f"Start today's {len(plan_titles)}-item review",
                    "mode": SessionMode.REVIEWING.value,
                    "quest_id": plan_items[0].get("quest_id"),
                    "pattern_id": plan_items[0].get("pattern_id"),
                    "blind_mode": True,
                    "prompt": f"Let's start with {plan_titles[0]}.",
                }
            )

        raw_current_quest = data.get("current_quest")
        current_quest_out: dict[str, Any] | None = None
        if raw_current_quest:
            resolved_qid = raw_current_quest.get("quest_id") or raw_current_quest.get(
                "id"
            )
            current_quest_out = (
                {
                    "quest_id": resolved_qid,
                    "title": raw_current_quest["title"],
                    "pattern_id": None,
                    "pattern_name": None,
                }
                if blind_mode
                else {
                    **raw_current_quest,
                    "quest_id": resolved_qid,
                }
            )
            suggested_actions.append(
                {
                    "id": "continue_quest",
                    "label": f"Continue {raw_current_quest['title']}",
                    "mode": SessionMode.PRACTICING.value,
                    "quest_id": resolved_qid,
                    "pattern_id": (
                        None if blind_mode else raw_current_quest.get("pattern_id")
                    ),
                    "blind_mode": blind_mode,
                    "prompt": f"Let's continue working on {raw_current_quest['title']}.",
                }
            )

        return {
            "greeting": greeting,
            "opening_message": opening_message,
            "review_plan": {
                "mode": plan_mode,
                "time_phrase": review_plan.get("time_phrase"),
                "items": [
                    {
                        "quest_id": it.get("quest_id"),
                        "title": it.get("title"),
                        "difficulty": it.get("difficulty"),
                        "memory_state": it.get("memory_state"),
                    }
                    for it in plan_items
                ],
            },
            "due_reviews_count": len(due_reviews),
            "current_quest": current_quest_out,
            "current_pattern": None
            if blind_mode
            else self.workflow.state.current_pattern,
            "mode": self.workflow.state.mode.value,
            "blind_mode": blind_mode,
            "suggested_actions": suggested_actions[:2],
        }

    @property
    def dashboard(self) -> dict | None:
        """Get the current dashboard state."""
        return self._dashboard_state

    @property
    def current_mode(self) -> SessionMode:
        """Get the current workflow mode."""
        return self.workflow.state.mode
