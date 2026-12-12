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
from ..ai.tracing import traced_turn
from ..mcp.client import MCPObsidianClient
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
        allow_browser: bool = True,
        enable_mcp: bool = True,
        solutions_dir: Path | None = None,
    ):
        self.db = db
        self.user_id = user_id
        self.max_tool_iterations = max_tool_iterations
        self.allow_browser = allow_browser
        self.enable_mcp = enable_mcp
        self.solutions_dir = solutions_dir

        self.tools = ToolRegistry()
        self.session = SessionManager(db, user_id)
        self.workflow = WorkflowManager()

        self._dashboard_state: dict | None = None
        self._student_context: str | None = None
        self._token_usage: TokenUsage | None = None
        self._mcp: MCPObsidianClient = MCPObsidianClient()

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

        # Connect MCP Obsidian only when enabled (disabled in browser studio)
        if self.enable_mcp:
            await self._mcp.connect()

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
    ) -> WorkflowState:
        """Explicitly transition session workflow mode, focus, and blind-mode flag."""
        self.workflow.transition_to(mode)
        if pattern_id is not None:
            self.workflow.state.current_pattern = pattern_id
        if quest_id is not None:
            self.workflow.state.current_quest = quest_id
        if blind_mode is not None:
            self.workflow.state.metadata["blind_mode"] = blind_mode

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
        """Clean up external agent resources (e.g., MCP connections)."""
        await self._mcp.close()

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
        """Refresh the comprehensive student context for system prompt."""
        try:
            self._student_context = await build_student_context(
                self.db, self.user_id, session_id=self._active_session_id()
            )
        except Exception:
            self._student_context = None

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

    def get_system_prompt(self) -> list[dict]:
        """Get the system prompt as cache_control-tagged blocks with student context.

        Returned as blocks (not a flat string) so the large static prompt can
        be served from Anthropic's prompt cache independently of the small,
        per-turn dynamic student context. get_ai_response_with_tools flattens
        this to a string automatically when routed to OpenAI.
        """
        return get_agent_system_blocks(
            dashboard_state=self._dashboard_state,
            student_context=self._student_context,
        )

    def get_tools_for_llm(self) -> list[dict]:
        """Get tool definitions for the agent (local + MCP)."""
        tools = self.tools.to_anthropic_tools()
        tools.extend(self._mcp.get_tools_for_llm())
        return tools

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

        self.workflow.increment_message_count()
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
                            tc.name == "show_visual_trace"
                            and raw_res.success
                            and isinstance(raw_res.data, dict)
                        ):
                            yield AgentStreamEvent(
                                type="visual_trace", data=raw_res.data
                            )

                    yield AgentStreamEvent(
                        type="state_updated",
                        data={
                            "workflow_state": self._public_workflow_dict(),
                            "tools": [tc.name for tc in response.tool_calls],
                        },
                    )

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

            # Route MCP tool calls separately (no workflow hooks)
            if self.enable_mcp and self._mcp.is_mcp_tool(tc.name):
                try:
                    content = await self._mcp.call_tool(tc.name, tc.arguments)
                    results.append(
                        LLMToolResult(
                            tool_use_id=tc.id,
                            content=content,
                            is_error=False,
                        )
                    )
                    raw_results.append(ToolResult(success=True, message=content))
                    if isinstance(self.session, SessionManager):
                        await self.session.add_tool_result(
                            tc.name, content, tool_use_id=tc.id, turn_id=turn_id
                        )
                    else:
                        await self.session.add_tool_result(tc.name, content)
                except Exception as e:
                    error_msg = f"MCP tool failed: {e}"
                    errors_for_ui.append({"tool": tc.name, "error": str(e)})
                    results.append(
                        LLMToolResult(
                            tool_use_id=tc.id,
                            content=error_msg,
                            is_error=True,
                        )
                    )
                    raw_results.append(ToolResult(success=False, error=error_msg))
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
                continue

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
            self.workflow.start_quest(
                quest_id=data.get("quest_id", ""),
                pattern_id=data.get("pattern_id", ""),
                progress=0,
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

    async def get_daily_briefing(self) -> dict[str, Any]:
        """Return a structured, zero-LLM-cost opening briefing for the browser UI."""
        await self._refresh_dashboard()
        data = self._dashboard_state or {}
        due_reviews = await self.db.get_due_reviews(self.user_id)
        greeting = await self.get_greeting()

        blind_mode = bool(
            (
                getattr(self.session, "session", None)
                and self.session.session.metadata.get("blind_mode")
            )
            or self.workflow.state.metadata.get("blind_mode")
        )

        suggested_actions: list[dict[str, Any]] = []
        if due_reviews:
            suggested_actions.append(
                {
                    "id": "daily_review",
                    "label": f"Start Daily Review ({min(len(due_reviews), 4)} due)",
                    "mode": SessionMode.REVIEWING.value,
                    "blind_mode": True,
                    "prompt": "Let's start my daily spaced-repetition review in blind mode. Quiz me on the first due problem without naming the pattern.",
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
                    "prompt": f"Let's continue working on {raw_current_quest['title']}. Ask me a Socratic check-in question about my current approach.",
                }
            )

        weak_patterns = data.get("weak_patterns") or []
        if weak_patterns:
            weak = weak_patterns[0]
            suggested_actions.append(
                {
                    "id": "learn_pattern",
                    "label": f"Learn {weak['pattern_name']}",
                    "mode": SessionMode.LEARNING.value,
                    "pattern_id": weak.get("pattern_id"),
                    "prompt": f"Teach me the {weak['pattern_name']} pattern from first principles using Socratic questions.",
                }
            )

        suggested_actions.append(
            {
                "id": "pattern_drill",
                "label": "3-min Pattern Drill",
                "mode": SessionMode.REVIEWING.value,
                "blind_mode": True,
                "prompt": "Give me a quick 3-minute blind pattern recognition drill with a short problem scenario and ask me to identify the pattern and constraint signal.",
            }
        )

        return {
            "greeting": greeting,
            "due_reviews_count": len(due_reviews),
            "current_quest": current_quest_out,
            "current_pattern": None
            if blind_mode
            else self.workflow.state.current_pattern,
            "mode": self.workflow.state.mode.value,
            "blind_mode": blind_mode,
            "suggested_actions": suggested_actions[:4],
        }

    @property
    def dashboard(self) -> dict | None:
        """Get the current dashboard state."""
        return self._dashboard_state

    @property
    def current_mode(self) -> SessionMode:
        """Get the current workflow mode."""
        return self.workflow.state.mode
