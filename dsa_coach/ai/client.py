"""LLM client for Anthropic and OpenAI.

Every call streams. ``stream_ai_response_with_tools`` is the only way to a
provider, and ``get_ai_response`` reads one whole answer from it.
"""

from __future__ import annotations

import json
import os
from collections.abc import AsyncIterator
from dataclasses import dataclass, field, replace
from typing import Any

from .formatting import (
    _convert_messages_to_openai,
    _convert_messages_to_openai_responses,
    _convert_tools_to_openai,
    _convert_tools_to_openai_responses,
    _flatten_system_blocks,
    _with_single_cache_breakpoint,
)
from .tracing import traced_generation

# Load environment variables
try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:
    pass

# Try to import API clients
OPENAI_AVAILABLE = False
ANTHROPIC_AVAILABLE = False

try:
    import openai

    OPENAI_AVAILABLE = True
except ImportError:
    pass

try:
    import anthropic

    ANTHROPIC_AVAILABLE = True
except ImportError:
    pass

# Configuration
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
OPENAI_BASE_URL = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1")
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY")
PREFERRED_PROVIDER = os.getenv("LLM_PROVIDER", "anthropic")  # or "openai"

# Model settings (override via env to bump models without code changes)
OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-6-sol")
ANTHROPIC_MODEL = os.getenv("ANTHROPIC_MODEL", "claude-sonnet-5")

# Reasoning effort for OpenAI tool-calling requests.
# On /v1/responses, reasoning-native models (e.g. gpt-6.3-astra, gpt-6.2-sol)
# require effort >= "low", while fast models (e.g. gpt-6-sol, gpt-5.6-terra)
# accept "none". Set OPENAI_REASONING_EFFORT=off to omit reasoning config.
OPENAI_REASONING_EFFORT = os.getenv("OPENAI_REASONING_EFFORT", "none")

# OpenAI API transport: "auto" uses /v1/responses for api.openai.com (unlocking
# reasoning-native GPT-6.x models + cached token metrics) and /v1/chat/completions
# for third-party OpenAI-compatible proxies. Set "responses" or "chat_completions"
# to force a specific transport.
OPENAI_API_MODE = os.getenv("OPENAI_API_MODE", "auto")

# Optional OpenAI reasoning summary mode ("auto" | "concise" | "detailed" | "off").
# Streams reasoning summaries into the UI's `Thought · reasoning` whisper when
# reasoning_effort is enabled (anything other than "none"/"off").
OPENAI_REASONING_SUMMARY = os.getenv("OPENAI_REASONING_SUMMARY", "auto")

# Extended Thinking (Anthropic only). All current models use adaptive thinking, where
# Claude decides when/how much to think; THINKING_BUDGET just toggles it on/off (0 disables)
# and sizes the max_tokens buffer, and THINKING_EFFORT guides thinking depth.
THINKING_BUDGET = int(os.getenv("THINKING_BUDGET", "10000"))
THINKING_EFFORT = os.getenv("THINKING_EFFORT")  # "low"/"medium"/"high"/"xhigh"/"max"

DEFAULT_MAX_TOKENS = 4096


def _anthropic_headers() -> dict[str, str] | None:
    workspace_id = os.getenv("ANTHROPIC_WORKSPACE_ID")
    return {"anthropic-workspace-id": workspace_id} if workspace_id else None


@dataclass
class LLMConfig:
    """Settings of one call. ``None`` means the default from the environment."""

    provider: str | None = None
    model: str | None = None
    enable_thinking: bool | None = None
    thinking_budget: int | None = None
    thinking_effort: str | None = None
    openai_reasoning_effort: str | None = None
    openai_api_mode: str | None = None
    openai_reasoning_summary: str | None = None
    api_key: str | None = None
    base_url: str | None = None


NO_PROVIDER = (
    "No LLM provider available. Please:\n"
    "1. pip install openai anthropic python-dotenv\n"
    "2. Create .env file with OPENAI_API_KEY or ANTHROPIC_API_KEY"
)


def active_provider(config: LLMConfig | None = None) -> str | None:
    """Return the provider that answers, or ``None`` if there is none.

    This is the only place that chooses. The preferred provider answers if it has
    a key, else the other one. A config with its own model or key never moves to
    the other provider: that model and that key belong to the preferred one.
    """
    cfg = config or LLMConfig()
    preferred = cfg.provider or PREFERRED_PROVIDER
    ready = {
        "openai": OPENAI_AVAILABLE and bool(cfg.api_key or OPENAI_API_KEY),
        "anthropic": ANTHROPIC_AVAILABLE and bool(cfg.api_key or ANTHROPIC_API_KEY),
    }
    if ready.get(preferred):
        return preferred
    if cfg.model or cfg.api_key:
        return None
    return next((name for name, ok in ready.items() if ok), None)


def _with_defaults(config: LLMConfig | None, provider: str) -> LLMConfig:
    """Return the settings for a call to ``provider``, with every default filled in."""
    cfg = config or LLMConfig()
    is_openai = provider == "openai"

    def pick(value: Any, default: Any) -> Any:
        return default if value is None else value

    budget = pick(cfg.thinking_budget, THINKING_BUDGET)
    return LLMConfig(
        provider=provider,
        model=cfg.model or (OPENAI_MODEL if is_openai else ANTHROPIC_MODEL),
        api_key=cfg.api_key or (OPENAI_API_KEY if is_openai else ANTHROPIC_API_KEY),
        base_url=cfg.base_url or (OPENAI_BASE_URL if is_openai else None),
        enable_thinking=pick(cfg.enable_thinking, budget > 0),
        thinking_budget=budget,
        thinking_effort=pick(cfg.thinking_effort, THINKING_EFFORT),
        openai_reasoning_effort=pick(
            cfg.openai_reasoning_effort, OPENAI_REASONING_EFFORT
        ),
        openai_api_mode=cfg.openai_api_mode or OPENAI_API_MODE,
        openai_reasoning_summary=pick(
            cfg.openai_reasoning_summary, OPENAI_REASONING_SUMMARY
        ),
    )


def active_model() -> str | None:
    """Return the model that answers in the chat with the current settings."""
    provider = active_provider()
    return _with_defaults(None, provider).model if provider else None


def teaching_config(config: LLMConfig | None) -> LLMConfig:
    """Scope example verification to this request, preserving provider opt-outs."""
    cfg = config or LLMConfig()
    if (active_provider(cfg) or cfg.provider) != "openai":
        # Anthropic already enables adaptive thinking for positive budgets.
        return cfg
    effort = cfg.openai_reasoning_effort or OPENAI_REASONING_EFFORT
    if (
        effort == "none"
        and cfg.enable_thinking is not False
        and (cfg.model or OPENAI_MODEL).startswith(("gpt-5", "gpt-6", "o3", "o4"))
    ):
        effort = "low"
    return replace(cfg, openai_reasoning_effort=effort, openai_reasoning_summary="off")


@dataclass
class StreamChunk:
    """Incremental chunk emitted by streaming LLM calls."""

    type: str  # "thinking_delta" | "text_delta" | "response_complete"
    text: str = ""
    response: LLMResponse | None = None


@dataclass
class ToolCall:
    """Represents a tool call request from the LLM."""

    id: str
    name: str
    arguments: dict[str, Any]


@dataclass
class LLMResponse:
    """Response from an LLM, which may include tool calls."""

    content: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)
    stop_reason: str = "end_turn"
    # Token usage from API response
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_creation_tokens: int = 0
    # Extended thinking content (Anthropic only, empty for OpenAI)
    thinking: str = ""
    thinking_signature: str = ""  # Signature required for replaying thinking blocks

    @property
    def has_tool_calls(self) -> bool:
        """Check if response includes tool calls."""
        return len(self.tool_calls) > 0


@dataclass
class TokenUsage:
    """Track token usage for a single LLM call.

    Shows how much of the context window was used in the most recent call.
    The context window limit (200k for Claude, 128k for GPT-4o) applies
    per-call, not cumulatively.

    Attributes:
        input_tokens: Input tokens (prompt) for this call
        output_tokens: Output tokens (response) for this call
        cache_read_tokens: Tokens read from Anthropic prompt cache
        cache_creation_tokens: Tokens written to Anthropic prompt cache
        context_limit: Maximum context window for the model
    """

    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_creation_tokens: int = 0
    context_limit: int = 200_000  # Default to Claude Sonnet

    @property
    def percentage_used(self) -> float:
        """Percentage of context window consumed by this call.

        Includes cache_read_tokens and cache_creation_tokens: once prompt
        caching is enabled, `input_tokens` alone is only the *uncached*
        remainder (per Anthropic's usage semantics), so using it alone would
        silently under-report real context-window usage.
        """
        if self.context_limit == 0:
            return 0.0
        total_prompt_tokens = (
            self.input_tokens + self.cache_read_tokens + self.cache_creation_tokens
        )
        return (total_prompt_tokens / self.context_limit) * 100

    def set_from_response(self, response: LLMResponse) -> None:
        """Set token usage from an LLM response (replaces, does not accumulate).

        Args:
            response: The LLM response containing token usage data
        """
        self.input_tokens = response.input_tokens
        self.output_tokens = response.output_tokens
        self.cache_read_tokens = response.cache_read_tokens
        self.cache_creation_tokens = response.cache_creation_tokens


def check_ai_available() -> tuple[bool, str]:
    """Return whether the coach can answer, and a message for the learner."""
    provider = active_provider()
    if provider is None:
        return False, NO_PROVIDER
    name = {"anthropic": "Anthropic", "openai": "OpenAI"}[provider]
    return True, f"{name} API available"


def _is_on(setting: str | None) -> bool:
    return bool(setting) and str(setting).lower() != "off"


def _parse_arguments(raw: str) -> dict[str, Any]:
    """Read the arguments of a tool call. Broken JSON gives no arguments."""
    try:
        return json.loads(raw.strip() or "{}")
    except json.JSONDecodeError:
        return {}


def _complete(generation: Any, response: LLMResponse) -> StreamChunk:
    """Send the whole answer to the trace, and return the last chunk of a stream."""
    generation.update(
        output={
            "content": response.content,
            "thinking": response.thinking,
            "tool_calls": [
                {"name": tc.name, "arguments": tc.arguments}
                for tc in response.tool_calls
            ],
        },
        usage_details={
            "input": response.input_tokens,
            "output": response.output_tokens,
            "cache_read_input_tokens": response.cache_read_tokens,
            "cache_creation_input_tokens": response.cache_creation_tokens,
        },
        metadata={"stop_reason": response.stop_reason},
    )
    return StreamChunk(type="response_complete", response=response)


async def _stream_anthropic(
    messages: list[dict],
    system: str | list[dict[str, Any]],
    tools: list[dict],
    max_tokens: int,
    config: LLMConfig,
) -> AsyncIterator[StreamChunk]:
    """Stream an answer of Anthropic, with adaptive thinking.

    The last chunk keeps the signature of the thinking, for the next request.
    """
    # The limit covers the thinking and the answer together.
    budget = config.thinking_budget or 0
    if config.enable_thinking and budget > 0:
        max_tokens = max(max_tokens, budget + DEFAULT_MAX_TOKENS)

    # The tool loop sends the same messages again each time, so cache them too.
    cached_messages = _with_single_cache_breakpoint(messages)
    kwargs: dict[str, Any] = {
        "model": config.model,
        "max_tokens": max_tokens,
        "system": system,
        "messages": cached_messages,
    }
    if tools:
        kwargs["tools"] = tools

    kwargs["thinking"] = {"type": "adaptive" if config.enable_thinking else "disabled"}
    if config.enable_thinking and config.thinking_effort:
        kwargs["output_config"] = {"effort": config.thinking_effort}

    with traced_generation(
        name="anthropic-chat-stream",
        provider="anthropic",
        model=str(config.model),
        input_data={"system": system, "messages": cached_messages},
        metadata={
            "thinking_enabled": config.enable_thinking,
            "thinking_effort": config.thinking_effort,
            "tool_count": len(tools) if tools else 0,
        },
    ) as generation:
        async with (
            anthropic.AsyncAnthropic(
                api_key=config.api_key, default_headers=_anthropic_headers()
            ) as client,
            client.messages.stream(**kwargs) as stream,
        ):
            async for event in stream:
                if getattr(event, "type", None) != "content_block_delta":
                    continue
                delta = getattr(event, "delta", None)
                delta_type = getattr(delta, "type", None)
                if delta_type == "thinking_delta":
                    chunk_text = getattr(delta, "thinking", "")
                    if chunk_text:
                        yield StreamChunk(type="thinking_delta", text=chunk_text)
                elif delta_type == "text_delta":
                    chunk_text = getattr(delta, "text", "")
                    if chunk_text:
                        yield StreamChunk(type="text_delta", text=chunk_text)

            final_message = await stream.get_final_message()

        usage = getattr(final_message, "usage", None)
        input_tokens = usage.input_tokens if usage else 0
        output_tokens = usage.output_tokens if usage else 0
        cache_read = getattr(usage, "cache_read_input_tokens", 0) or 0 if usage else 0
        cache_creation = (
            getattr(usage, "cache_creation_input_tokens", 0) or 0 if usage else 0
        )

        content = ""
        thinking_content = ""
        thinking_signature = ""
        tool_calls: list[ToolCall] = []

        for block in getattr(final_message, "content", []):
            btype = getattr(block, "type", None)
            if btype == "thinking":
                thinking_content += getattr(block, "thinking", "")
                thinking_signature = (
                    getattr(block, "signature", "") or thinking_signature
                )
            elif btype == "text":
                content += getattr(block, "text", "")
            elif btype == "tool_use":
                tool_calls.append(
                    ToolCall(
                        id=block.id,
                        name=block.name,
                        arguments=block.input,
                    )
                )

        stop_reason = getattr(final_message, "stop_reason", "end_turn") or "end_turn"
        yield _complete(
            generation,
            LLMResponse(
                content=content,
                tool_calls=tool_calls,
                stop_reason=stop_reason,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                cache_read_tokens=cache_read,
                cache_creation_tokens=cache_creation,
                thinking=thinking_content,
                thinking_signature=thinking_signature,
            ),
        )


async def _stream_openai_chat(
    messages: list[dict],
    system: str | list[dict[str, Any]],
    tools: list[dict],
    max_tokens: int,
    config: LLMConfig,
) -> AsyncIterator[StreamChunk]:
    """Stream an answer of the Chat Completions API, for OpenAI-compatible services."""
    openai_messages = [
        {"role": "system", "content": _flatten_system_blocks(system)},
        *_convert_messages_to_openai(messages),
    ]
    kwargs: dict[str, Any] = {
        "model": config.model,
        "messages": openai_messages,
        "max_completion_tokens": max_tokens,
        "stream": True,
        "stream_options": {"include_usage": True},
    }
    if tools:
        kwargs["tools"] = _convert_tools_to_openai(tools)
        # Reasoning models refuse tools in this API without an explicit effort.
        if _is_on(config.openai_reasoning_effort):
            kwargs["reasoning_effort"] = config.openai_reasoning_effort

    with traced_generation(
        name="openai-chat-stream",
        provider="openai",
        model=str(config.model),
        input_data=openai_messages,
        metadata={"tool_count": len(tools) if tools else 0},
    ) as generation:
        content_parts: list[str] = []
        assembled_calls: dict[int, dict[str, str]] = {}
        finish_reason = "stop"
        input_tokens = 0
        output_tokens = 0

        async with openai.AsyncOpenAI(
            api_key=config.api_key, base_url=config.base_url
        ) as client:
            stream = await client.chat.completions.create(**kwargs)
            async for chunk in stream:
                usage = getattr(chunk, "usage", None)
                if usage is not None:
                    input_tokens = getattr(usage, "prompt_tokens", 0) or 0
                    output_tokens = getattr(usage, "completion_tokens", 0) or 0

                choices = getattr(chunk, "choices", None) or []
                if not choices:
                    continue
                choice = choices[0]
                if getattr(choice, "finish_reason", None):
                    finish_reason = choice.finish_reason

                delta = getattr(choice, "delta", None)
                if delta is None:
                    continue

                delta_content = getattr(delta, "content", None)
                if delta_content:
                    content_parts.append(delta_content)
                    yield StreamChunk(type="text_delta", text=delta_content)

                for tc_delta in getattr(delta, "tool_calls", None) or []:
                    idx = int(getattr(tc_delta, "index", 0))
                    entry = assembled_calls.setdefault(
                        idx, {"id": "", "name": "", "arguments": ""}
                    )
                    if getattr(tc_delta, "id", None):
                        entry["id"] = tc_delta.id
                    fn = getattr(tc_delta, "function", None)
                    if fn is not None:
                        if getattr(fn, "name", None):
                            entry["name"] += fn.name
                        if getattr(fn, "arguments", None):
                            entry["arguments"] += fn.arguments

        content = "".join(content_parts)
        tool_calls: list[ToolCall] = []
        for idx in sorted(assembled_calls):
            entry = assembled_calls[idx]
            tool_calls.append(
                ToolCall(
                    id=entry["id"] or f"call_{idx}",
                    name=entry["name"],
                    arguments=_parse_arguments(entry["arguments"]),
                )
            )

        yield _complete(
            generation,
            LLMResponse(
                content=content,
                tool_calls=tool_calls,
                stop_reason=finish_reason,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
            ),
        )


def _should_use_openai_responses(config: LLMConfig) -> bool:
    """Decide whether to call OpenAI /v1/responses vs /v1/chat/completions."""
    mode = (config.openai_api_mode or "auto").strip().lower()
    if mode == "responses":
        return True
    if mode in ("chat_completions", "chat", "completions"):
        return False
    # Auto mode: use Responses API on official OpenAI endpoints; fall back to
    # Chat Completions for third-party OpenAI-compatible proxies (Gemini, Ollama, etc.).
    normalized = (config.base_url or "").strip().lower()
    return not normalized or "api.openai.com" in normalized


async def _stream_openai_responses(
    messages: list[dict],
    system: str | list[dict[str, Any]],
    tools: list[dict],
    max_tokens: int,
    config: LLMConfig,
) -> AsyncIterator[StreamChunk]:
    """Stream an answer of the OpenAI Responses API, with reasoning summaries."""
    instructions = _flatten_system_blocks(system)
    input_items = _convert_messages_to_openai_responses(messages)
    responses_tools = _convert_tools_to_openai_responses(tools) if tools else []

    kwargs: dict[str, Any] = {
        "model": config.model,
        "instructions": instructions,
        "input": input_items,
        "max_output_tokens": max_tokens,
        "store": False,
        "stream": True,
    }
    if responses_tools:
        kwargs["tools"] = responses_tools

    effort = config.openai_reasoning_effort
    if effort and _is_on(effort):
        reasoning: dict[str, Any] = {"effort": effort}
        if effort.lower() != "none" and _is_on(config.openai_reasoning_summary):
            reasoning["summary"] = config.openai_reasoning_summary
        kwargs["reasoning"] = reasoning

    with traced_generation(
        name="openai-responses-stream",
        provider="openai",
        model=str(config.model),
        input_data={"instructions": instructions, "input": input_items},
        metadata={
            "api_mode": "responses",
            "reasoning_effort": effort,
            "tool_count": len(responses_tools),
        },
    ) as generation:
        content_parts: list[str] = []
        thinking_parts: list[str] = []
        pending_calls: dict[str, dict[str, str]] = {}
        finalized_calls: dict[str, ToolCall] = {}
        call_order: list[str] = []
        stop_reason = "end_turn"
        input_tokens = 0
        output_tokens = 0
        cache_read_tokens = 0
        cut_off = ""  # why the answer stopped before its end

        async with openai.AsyncOpenAI(
            api_key=config.api_key, base_url=config.base_url
        ) as client:
            stream = await client.responses.create(**kwargs)
            async for event in stream:
                ev_type = getattr(event, "type", None)

                if ev_type == "response.output_text.delta":
                    delta_text = getattr(event, "delta", "")
                    if delta_text:
                        content_parts.append(delta_text)
                        yield StreamChunk(type="text_delta", text=delta_text)

                elif ev_type == "response.reasoning_summary_text.delta":
                    delta_think = getattr(event, "delta", "")
                    if delta_think:
                        thinking_parts.append(delta_think)
                        yield StreamChunk(type="thinking_delta", text=delta_think)

                elif ev_type == "response.output_item.added":
                    item = getattr(event, "item", None)
                    if getattr(item, "type", None) == "function_call":
                        item_id = getattr(item, "id", "") or getattr(
                            item, "call_id", ""
                        )
                        call_id = getattr(item, "call_id", "") or item_id
                        pending_calls[item_id] = {
                            "call_id": call_id,
                            "name": getattr(item, "name", "") or "",
                            "arguments": getattr(item, "arguments", "") or "",
                        }
                        if call_id and call_id not in call_order:
                            call_order.append(call_id)

                elif ev_type == "response.function_call_arguments.delta":
                    item_id = getattr(event, "item_id", "")
                    delta_args = getattr(event, "delta", "")
                    if item_id in pending_calls and delta_args:
                        pending_calls[item_id]["arguments"] += delta_args

                elif ev_type == "response.function_call_arguments.done":
                    item_id = getattr(event, "item_id", "")
                    full_args = getattr(event, "arguments", None)
                    if item_id in pending_calls and full_args is not None:
                        pending_calls[item_id]["arguments"] = full_args

                elif ev_type == "response.output_item.done":
                    item = getattr(event, "item", None)
                    if getattr(item, "type", None) == "function_call":
                        call_id = (
                            getattr(item, "call_id", "")
                            or getattr(item, "id", "")
                            or f"call_{len(finalized_calls)}"
                        )
                        if call_id not in call_order:
                            call_order.append(call_id)
                        finalized_calls[call_id] = ToolCall(
                            id=call_id,
                            name=getattr(item, "name", "") or "",
                            arguments=_parse_arguments(
                                getattr(item, "arguments", "") or ""
                            ),
                        )

                elif ev_type in ("response.completed", "response.incomplete"):
                    resp = getattr(event, "response", None)
                    if ev_type == "response.incomplete":
                        details = getattr(resp, "incomplete_details", None)
                        cut_off = getattr(details, "reason", None) or "incomplete"
                    usage = getattr(resp, "usage", None)
                    if usage is not None:
                        total_in = getattr(usage, "input_tokens", 0) or 0
                        details = getattr(usage, "input_tokens_details", None)
                        cached = getattr(details, "cached_tokens", 0) or 0
                        # Normalize to uncached input_tokens so TokenUsage
                        # (input_tokens + cache_read_tokens) does not double-count.
                        cache_read_tokens = cached
                        input_tokens = max(0, total_in - cached)
                        output_tokens = getattr(usage, "output_tokens", 0) or 0

                elif ev_type == "response.failed":
                    resp = getattr(event, "response", None)
                    err = getattr(resp, "error", None)
                    err_msg = getattr(err, "message", None) or str(err or "failed")
                    raise RuntimeError(f"OpenAI Responses API failed: {err_msg}")

                elif ev_type == "error":
                    err_msg = getattr(event, "message", None) or str(event)
                    raise RuntimeError(f"OpenAI Responses API error: {err_msg}")

        # Reconcile any pending calls that didn't emit output_item.done
        for pending in pending_calls.values():
            cid = pending["call_id"]
            if cid and cid not in finalized_calls:
                finalized_calls[cid] = ToolCall(
                    id=cid,
                    name=pending["name"],
                    arguments=_parse_arguments(pending["arguments"]),
                )

        tool_calls = [
            finalized_calls[cid] for cid in call_order if cid in finalized_calls
        ]
        if tool_calls:
            stop_reason = "tool_use"
        stop_reason = cut_off or stop_reason

        yield _complete(
            generation,
            LLMResponse(
                content="".join(content_parts),
                tool_calls=tool_calls,
                stop_reason=stop_reason,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                cache_read_tokens=cache_read_tokens,
                thinking="".join(thinking_parts),
            ),
        )


async def stream_ai_response_with_tools(
    messages: list[dict],
    system_prompt: str | list[dict[str, Any]],
    tools: list[dict],
    max_tokens: int = DEFAULT_MAX_TOKENS,
    config: LLMConfig | None = None,
) -> AsyncIterator[StreamChunk]:
    """Stream an answer from the active provider.

    Yields ``thinking_delta`` and ``text_delta`` chunks as they arrive, then one
    ``response_complete`` chunk with the whole answer, tool calls and usage.
    Messages, system blocks and tools have Anthropic's format for every provider.
    """
    provider = active_provider(config)
    if provider is None:
        raise RuntimeError(NO_PROVIDER)
    cfg = _with_defaults(config, provider)
    if provider == "anthropic":
        stream = _stream_anthropic
    elif _should_use_openai_responses(cfg):
        stream = _stream_openai_responses
    else:
        stream = _stream_openai_chat
    async for chunk in stream(
        messages=messages,
        system=system_prompt,
        tools=tools,
        max_tokens=max_tokens,
        config=cfg,
    ):
        yield chunk


async def get_ai_response(
    message: str, system_prompt: str, max_tokens: int = DEFAULT_MAX_TOKENS
) -> str:
    """Return one whole answer to one message, without tools or extra thinking."""
    answer: LLMResponse | None = None
    async for chunk in stream_ai_response_with_tools(
        messages=[{"role": "user", "content": message}],
        system_prompt=system_prompt,
        tools=[],
        max_tokens=max_tokens,
        # "off" leaves the reasoning of an OpenAI model at its own default.
        config=LLMConfig(enable_thinking=False, openai_reasoning_effort="off"),
    ):
        answer = chunk.response or answer
    if answer is None:
        raise RuntimeError("LLM stream ended without a final response")
    return answer.content
