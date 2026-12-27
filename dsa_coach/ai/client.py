"""LLM client abstraction for AI mentorship.

Supports both synchronous and async calls, with tool calling for agent mode.
"""

from __future__ import annotations

import json
import os
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any

from .formatting import (
    ToolResult,
    _convert_messages_to_openai,
    _convert_messages_to_openai_responses,
    _convert_tools_to_openai,
    _convert_tools_to_openai_responses,
    _flatten_system_blocks,
    _with_single_cache_breakpoint,
    format_tool_result_for_anthropic,
    format_tool_result_for_openai,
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

DEFAULT_MAX_TOKENS = 4096  # Raised from 4096. (20k is possible for high-context models like Claude 2/3 and GPT-4o)


def _anthropic_headers() -> dict[str, str] | None:
    workspace_id = os.getenv("ANTHROPIC_WORKSPACE_ID")
    return {"anthropic-workspace-id": workspace_id} if workspace_id else None


@dataclass
class LLMConfig:
    """Per-call LLM configuration overriding module/env defaults."""

    provider: str | None = None
    model: str | None = None
    max_tokens: int = DEFAULT_MAX_TOKENS
    enable_thinking: bool | None = None
    thinking_budget: int | None = None
    thinking_effort: str | None = None
    openai_reasoning_effort: str | None = None
    openai_api_mode: str | None = None
    openai_reasoning_summary: str | None = None
    api_key: str | None = None
    base_url: str | None = None

    @classmethod
    def from_env(cls) -> LLMConfig:
        """Build an LLMConfig snapshot from current module/env defaults."""
        return cls(
            provider=PREFERRED_PROVIDER,
            max_tokens=DEFAULT_MAX_TOKENS,
            thinking_budget=THINKING_BUDGET,
            thinking_effort=THINKING_EFFORT,
            openai_reasoning_effort=OPENAI_REASONING_EFFORT,
            openai_api_mode=OPENAI_API_MODE,
            openai_reasoning_summary=OPENAI_REASONING_SUMMARY or None,
        )


def teaching_config(config: LLMConfig | None) -> LLMConfig:
    """Scope example verification to this request, preserving provider opt-outs."""
    from dataclasses import replace

    cfg = config or LLMConfig.from_env()
    if (cfg.provider or PREFERRED_PROVIDER) != "openai":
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
    raw_response: Any = None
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
    def total_tokens(self) -> int:
        """Total tokens consumed in this call (input + output)."""
        return self.input_tokens + self.output_tokens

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

    @property
    def is_warning_threshold(self) -> bool:
        """Check if usage is at or above 75% warning threshold."""
        return self.percentage_used >= 75.0

    def set_from_response(self, response: LLMResponse) -> None:
        """Set token usage from an LLM response (replaces, does not accumulate).

        Args:
            response: The LLM response containing token usage data
        """
        self.input_tokens = response.input_tokens
        self.output_tokens = response.output_tokens
        self.cache_read_tokens = response.cache_read_tokens
        self.cache_creation_tokens = response.cache_creation_tokens

    def format_display(self) -> str:
        """Format token usage for terminal display.

        The numerator matches percentage_used's total (input + cache_read +
        cache_creation), so the displayed count and percentage stay consistent
        once caching is enabled.

        Returns:
            Formatted string like "15,234/200,000 (7.6%)"
        """
        total_prompt_tokens = (
            self.input_tokens + self.cache_read_tokens + self.cache_creation_tokens
        )
        return f"{total_prompt_tokens:,}/{self.context_limit:,} ({self.percentage_used:.1f}%)"


def check_ai_available() -> tuple[bool, str]:
    """Check if AI features are available, honoring PREFERRED_PROVIDER first.

    Returns:
        Tuple of (is_available, message)
    """
    if PREFERRED_PROVIDER == "openai" and OPENAI_AVAILABLE and OPENAI_API_KEY:
        return True, "OpenAI API available"
    if PREFERRED_PROVIDER == "anthropic" and ANTHROPIC_AVAILABLE and ANTHROPIC_API_KEY:
        return True, "Anthropic API available"
    if ANTHROPIC_AVAILABLE and ANTHROPIC_API_KEY:
        return True, "Anthropic API available"
    if OPENAI_AVAILABLE and OPENAI_API_KEY:
        return True, "OpenAI API available"

    return (
        False,
        "No LLM provider available. Please:\n"
        "1. pip install openai anthropic python-dotenv\n"
        "2. Create .env file with OPENAI_API_KEY or ANTHROPIC_API_KEY",
    )


def call_openai(messages: list[dict], max_tokens: int = 1000) -> str:
    """Call OpenAI API.

    Args:
        messages: List of message dicts with role and content
        max_tokens: Maximum tokens in response

    Returns:
        Response text

    Raises:
        RuntimeError: If OpenAI is not available
    """
    if not OPENAI_AVAILABLE or not OPENAI_API_KEY:
        raise RuntimeError(
            "OpenAI not available. Install openai and set OPENAI_API_KEY."
        )

    client = openai.OpenAI(api_key=OPENAI_API_KEY, base_url=OPENAI_BASE_URL)

    response = client.chat.completions.create(
        model=OPENAI_MODEL,
        messages=messages,
        max_completion_tokens=max_tokens,
    )

    return response.choices[0].message.content


def call_anthropic(messages: list[dict], system: str, max_tokens: int = 1000) -> str:
    """Call Anthropic API.

    Args:
        messages: List of message dicts (user/assistant only)
        system: System prompt
        max_tokens: Maximum tokens in response

    Returns:
        Response text

    Raises:
        RuntimeError: If Anthropic is not available
    """
    if not ANTHROPIC_AVAILABLE or not ANTHROPIC_API_KEY:
        raise RuntimeError(
            "Anthropic not available. Install anthropic and set ANTHROPIC_API_KEY."
        )

    client = anthropic.Anthropic(
        api_key=ANTHROPIC_API_KEY, default_headers=_anthropic_headers()
    )

    response = client.messages.create(
        model=ANTHROPIC_MODEL, max_tokens=max_tokens, system=system, messages=messages
    )

    return response.content[0].text


def get_ai_response(
    user_message: str,
    system_prompt: str,
    max_tokens: int = 1000,
    conversation_history: list[dict] | None = None,
) -> str:
    """Get AI response from configured LLM provider.

    Args:
        user_message: User's message
        system_prompt: System prompt for context
        max_tokens: Maximum tokens in response
        conversation_history: Optional previous messages for context

    Returns:
        AI response text

    Raises:
        RuntimeError: If no LLM provider is available
    """
    # Build messages list
    if conversation_history:
        messages = conversation_history + [{"role": "user", "content": user_message}]
    else:
        messages = [{"role": "user", "content": user_message}]

    # Try preferred provider first
    if PREFERRED_PROVIDER == "anthropic" and ANTHROPIC_AVAILABLE and ANTHROPIC_API_KEY:
        return call_anthropic(
            messages=messages, system=system_prompt, max_tokens=max_tokens
        )
    if PREFERRED_PROVIDER == "openai" and OPENAI_AVAILABLE and OPENAI_API_KEY:
        # OpenAI needs system message in messages list
        openai_messages = [{"role": "system", "content": system_prompt}] + messages
        return call_openai(messages=openai_messages, max_tokens=max_tokens)

    # Fallback to whichever is available
    if ANTHROPIC_AVAILABLE and ANTHROPIC_API_KEY:
        return call_anthropic(
            messages=messages, system=system_prompt, max_tokens=max_tokens
        )
    if OPENAI_AVAILABLE and OPENAI_API_KEY:
        openai_messages = [{"role": "system", "content": system_prompt}] + messages
        return call_openai(messages=openai_messages, max_tokens=max_tokens)

    raise RuntimeError(
        "No LLM provider available. Please:\n"
        "1. pip install openai anthropic python-dotenv\n"
        "2. Create .env file with OPENAI_API_KEY or ANTHROPIC_API_KEY"
    )


def get_ai_response_with_usage(
    user_message: str,
    system_prompt: str,
    max_tokens: int = 2000,
) -> tuple[str, int, int]:
    """Like get_ai_response but also returns (text, input_tokens, output_tokens)."""
    messages = [{"role": "user", "content": user_message}]

    def _anthropic() -> tuple[str, int, int]:
        c = anthropic.Anthropic(
            api_key=ANTHROPIC_API_KEY, default_headers=_anthropic_headers()
        )
        r = c.messages.create(
            model=ANTHROPIC_MODEL,
            max_tokens=max_tokens,
            system=system_prompt,
            messages=messages,
        )
        return r.content[0].text, r.usage.input_tokens, r.usage.output_tokens

    def _openai() -> tuple[str, int, int]:
        c = openai.OpenAI(api_key=OPENAI_API_KEY, base_url=OPENAI_BASE_URL)
        r = c.chat.completions.create(
            model=OPENAI_MODEL,
            messages=[{"role": "system", "content": system_prompt}] + messages,
            max_completion_tokens=max_tokens,
        )
        u = r.usage
        return r.choices[0].message.content, u.prompt_tokens, u.completion_tokens

    if PREFERRED_PROVIDER == "anthropic" and ANTHROPIC_AVAILABLE and ANTHROPIC_API_KEY:
        return _anthropic()
    if PREFERRED_PROVIDER == "openai" and OPENAI_AVAILABLE and OPENAI_API_KEY:
        return _openai()
    if ANTHROPIC_AVAILABLE and ANTHROPIC_API_KEY:
        return _anthropic()
    if OPENAI_AVAILABLE and OPENAI_API_KEY:
        return _openai()
    raise RuntimeError(
        "No LLM provider available. Please:\n"
        "1. pip install openai anthropic python-dotenv\n"
        "2. Create .env file with OPENAI_API_KEY or ANTHROPIC_API_KEY"
    )


# ==================== Async API with Tool Calling ====================


def _build_thinking_kwargs(use_thinking: bool) -> dict[str, Any]:
    """Build the `thinking`/`output_config` kwargs for an Anthropic request.

    Always uses adaptive thinking (Claude decides when/how much to think), which all
    current models support. `output_config.effort` optionally guides thinking depth.
    """
    if not use_thinking:
        return {"thinking": {"type": "disabled"}}
    kwargs: dict[str, Any] = {"thinking": {"type": "adaptive"}}
    if THINKING_EFFORT:
        kwargs["output_config"] = {"effort": THINKING_EFFORT}
    return kwargs


async def call_anthropic_with_tools(
    messages: list[dict],
    system: str | list[dict[str, Any]],
    tools: list[dict],
    max_tokens: int = 4096,
    enable_thinking: bool | None = None,
) -> LLMResponse:
    """
    Call Anthropic API asynchronously with tool calling support and extended thinking.

    Args:
        messages: List of message dicts (user/assistant only)
        system: System prompt, either a plain string or a list of content
                blocks (e.g. from get_agent_system_blocks()). Blocks are
                passed straight through so any cache_control breakpoints
                reach the API unchanged.
        tools: List of tool definitions in Anthropic format
        max_tokens: Maximum tokens in response
        enable_thinking: Override for extended thinking. None uses THINKING_BUDGET,
                         False disables thinking (for continuation calls).

    Returns:
        LLMResponse with content, tool calls, and optional thinking
    """
    if not ANTHROPIC_AVAILABLE or not ANTHROPIC_API_KEY:
        raise RuntimeError(
            "Anthropic not available. Install anthropic and set ANTHROPIC_API_KEY."
        )

    # Determine if thinking should be enabled for this call
    use_thinking = THINKING_BUDGET > 0 if enable_thinking is None else enable_thinking

    # max_tokens is a hard cap on thinking + response combined; give thinking room to
    # work using THINKING_BUDGET as a sizing heuristic, plus a buffer for the response.
    effective_max_tokens = max_tokens
    if use_thinking and THINKING_BUDGET > 0:
        effective_max_tokens = max(max_tokens, THINKING_BUDGET + DEFAULT_MAX_TOKENS)

    # Cache the growing conversation history too: the tool-orchestration loop
    # resends the same messages prefix on every iteration, so this is at
    # least as valuable as caching the system prompt.
    cached_messages = _with_single_cache_breakpoint(messages)

    kwargs: dict[str, Any] = {
        "model": ANTHROPIC_MODEL,
        "max_tokens": effective_max_tokens,
        "system": system,
        "messages": cached_messages,
    }

    if tools:
        kwargs["tools"] = tools

    kwargs.update(_build_thinking_kwargs(use_thinking))

    with traced_generation(
        name="anthropic-chat",
        provider="anthropic",
        model=ANTHROPIC_MODEL,
        input_data={"system": system, "messages": cached_messages},
        metadata={
            "thinking_enabled": use_thinking,
            "thinking_effort": THINKING_EFFORT,
            "tool_count": len(tools) if tools else 0,
        },
    ) as generation:
        async with anthropic.AsyncAnthropic(
            api_key=ANTHROPIC_API_KEY, default_headers=_anthropic_headers()
        ) as client:
            response = await client.messages.create(**kwargs)

        usage = response.usage
        input_tokens = usage.input_tokens if usage else 0
        output_tokens = usage.output_tokens if usage else 0
        cache_read = getattr(usage, "cache_read_input_tokens", 0) or 0 if usage else 0
        cache_creation = (
            getattr(usage, "cache_creation_input_tokens", 0) or 0 if usage else 0
        )

        content = ""
        thinking_content = ""
        thinking_signature = ""
        tool_calls = []

        for block in response.content:
            if block.type == "thinking":
                thinking_content += getattr(block, "thinking", "")
                thinking_signature = getattr(block, "signature", "")
            elif block.type == "text":
                content += block.text
            elif block.type == "tool_use":
                tool_calls.append(
                    ToolCall(
                        id=block.id,
                        name=block.name,
                        arguments=block.input,
                    )
                )

        generation.update(
            output={
                "content": content,
                "thinking": thinking_content,
                "tool_calls": [
                    {"name": tc.name, "arguments": tc.arguments} for tc in tool_calls
                ],
            },
            usage_details={
                "input": input_tokens,
                "output": output_tokens,
                "cache_read_input_tokens": cache_read,
                "cache_creation_input_tokens": cache_creation,
            },
            metadata={"stop_reason": response.stop_reason},
        )

    return LLMResponse(
        content=content,
        tool_calls=tool_calls,
        stop_reason=response.stop_reason,
        raw_response=response,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        cache_read_tokens=cache_read,
        cache_creation_tokens=cache_creation,
        thinking=thinking_content,
        thinking_signature=thinking_signature,
    )


async def call_openai_with_tools(
    messages: list[dict],
    tools: list[dict],
    max_tokens: int = 4096,
    reasoning_effort: str | None = None,
) -> LLMResponse:
    """
    Call OpenAI API asynchronously with tool calling support.

    Args:
        messages: List of message dicts (including system)
        tools: List of tool definitions in OpenAI format
        max_tokens: Maximum tokens in response

    Returns:
        LLMResponse with content and/or tool calls
    """
    if not OPENAI_AVAILABLE or not OPENAI_API_KEY:
        raise RuntimeError(
            "OpenAI not available. Install openai and set OPENAI_API_KEY."
        )

    kwargs: dict[str, Any] = {
        "model": OPENAI_MODEL,
        "messages": messages,
        "max_completion_tokens": max_tokens,
    }

    if tools:
        kwargs["tools"] = tools
        # Latest reasoning models 400 on tool calls unless effort is explicit.
        effort = (
            reasoning_effort
            if reasoning_effort is not None
            else OPENAI_REASONING_EFFORT
        )
        if effort and effort.lower() != "off":
            kwargs["reasoning_effort"] = effort

    with traced_generation(
        name="openai-chat",
        provider="openai",
        model=OPENAI_MODEL,
        input_data=messages,
        metadata={"tool_count": len(tools) if tools else 0},
    ) as generation:
        async with openai.AsyncOpenAI(
            api_key=OPENAI_API_KEY, base_url=OPENAI_BASE_URL
        ) as client:
            response = await client.chat.completions.create(**kwargs)

        usage = response.usage
        input_tokens = usage.prompt_tokens if usage else 0
        output_tokens = usage.completion_tokens if usage else 0
        cache_read = 0
        cache_creation = 0

        message = response.choices[0].message
        content = message.content or ""
        tool_calls = []

        if message.tool_calls:
            for tc in message.tool_calls:
                tool_calls.append(
                    ToolCall(
                        id=tc.id,
                        name=tc.function.name,
                        arguments=json.loads(tc.function.arguments),
                    )
                )

        generation.update(
            output={
                "content": content,
                "tool_calls": [
                    {"name": tc.name, "arguments": tc.arguments} for tc in tool_calls
                ],
            },
            usage_details={"input": input_tokens, "output": output_tokens},
            metadata={"finish_reason": response.choices[0].finish_reason},
        )

    return LLMResponse(
        content=content,
        tool_calls=tool_calls,
        stop_reason=response.choices[0].finish_reason,
        raw_response=response,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        cache_read_tokens=cache_read,
        cache_creation_tokens=cache_creation,
    )


async def get_ai_response_with_tools(
    messages: list[dict],
    system_prompt: str | list[dict[str, Any]],
    tools: list[dict],
    max_tokens: int = 4096,
    enable_thinking: bool | None = None,
    reasoning_effort: str | None = None,
) -> LLMResponse:
    """
    Get AI response with tool calling support.

    Args:
        messages: Conversation messages
        system_prompt: System prompt for context, either a plain string or a
                       list of cache_control-tagged blocks (from
                       get_agent_system_blocks()). Blocks pass through
                       unchanged to Anthropic; they're flattened to a string
                       for OpenAI, which has no prompt-caching equivalent.
        tools: List of tool definitions (will be converted to provider format)
        max_tokens: Maximum tokens in response
        enable_thinking: Override for extended thinking (Anthropic only).
                         None uses default, False disables for continuations.

    Returns:
        LLMResponse with content and/or tool calls
    """
    # Try preferred provider first
    if PREFERRED_PROVIDER == "anthropic" and ANTHROPIC_AVAILABLE and ANTHROPIC_API_KEY:
        return await call_anthropic_with_tools(
            messages=messages,
            system=system_prompt,
            tools=tools,
            max_tokens=max_tokens,
            enable_thinking=enable_thinking,
        )
    if PREFERRED_PROVIDER == "openai" and OPENAI_AVAILABLE and OPENAI_API_KEY:
        converted_messages = _convert_messages_to_openai(messages)
        openai_messages = [
            {"role": "system", "content": _flatten_system_blocks(system_prompt)}
        ] + converted_messages
        openai_tools = _convert_tools_to_openai(tools)
        return await call_openai_with_tools(
            messages=openai_messages,
            tools=openai_tools,
            max_tokens=max_tokens,
            reasoning_effort=reasoning_effort,
        )

    # Fallback to whichever is available
    if ANTHROPIC_AVAILABLE and ANTHROPIC_API_KEY:
        return await call_anthropic_with_tools(
            messages=messages,
            system=system_prompt,
            tools=tools,
            max_tokens=max_tokens,
            enable_thinking=enable_thinking,
        )
    if OPENAI_AVAILABLE and OPENAI_API_KEY:
        converted_messages = _convert_messages_to_openai(messages)
        openai_messages = [
            {"role": "system", "content": _flatten_system_blocks(system_prompt)}
        ] + converted_messages
        openai_tools = _convert_tools_to_openai(tools)
        return await call_openai_with_tools(
            messages=openai_messages,
            tools=openai_tools,
            max_tokens=max_tokens,
            reasoning_effort=reasoning_effort,
        )

    raise RuntimeError(
        "No LLM provider available. Please:\n"
        "1. pip install openai anthropic python-dotenv\n"
        "2. Create .env file with OPENAI_API_KEY or ANTHROPIC_API_KEY"
    )


async def stream_anthropic_with_tools(
    messages: list[dict],
    system: str | list[dict[str, Any]],
    tools: list[dict],
    max_tokens: int = 4096,
    enable_thinking: bool | None = None,
    config: LLMConfig | None = None,
) -> AsyncIterator[StreamChunk]:
    """Stream an Anthropic tool-calling response with adaptive thinking.

    Yields ``thinking_delta`` and ``text_delta`` chunks as they arrive,
    followed by a single ``response_complete`` chunk whose ``LLMResponse``
    preserves exact content blocks, thinking signature, tool calls, and usage.
    """
    api_key = (
        config.api_key if config and config.api_key else None
    ) or ANTHROPIC_API_KEY
    if not ANTHROPIC_AVAILABLE or not api_key:
        raise RuntimeError(
            "Anthropic not available. Install anthropic and set ANTHROPIC_API_KEY."
        )

    model = (config.model if config and config.model else None) or ANTHROPIC_MODEL
    thinking_budget = (
        config.thinking_budget
        if config and config.thinking_budget is not None
        else THINKING_BUDGET
    )
    thinking_effort = (
        config.thinking_effort
        if config and config.thinking_effort is not None
        else THINKING_EFFORT
    )
    eff_enable = (
        config.enable_thinking
        if enable_thinking is None and config is not None
        else enable_thinking
    )
    use_thinking = thinking_budget > 0 if eff_enable is None else eff_enable

    effective_max_tokens = max_tokens
    if use_thinking and thinking_budget > 0:
        effective_max_tokens = max(max_tokens, thinking_budget + DEFAULT_MAX_TOKENS)

    cached_messages = _with_single_cache_breakpoint(messages)
    kwargs: dict[str, Any] = {
        "model": model,
        "max_tokens": effective_max_tokens,
        "system": system,
        "messages": cached_messages,
    }
    if tools:
        kwargs["tools"] = tools

    if not use_thinking:
        kwargs["thinking"] = {"type": "disabled"}
    else:
        kwargs["thinking"] = {"type": "adaptive"}
        if thinking_effort:
            kwargs["output_config"] = {"effort": thinking_effort}

    with traced_generation(
        name="anthropic-chat-stream",
        provider="anthropic",
        model=model,
        input_data={"system": system, "messages": cached_messages},
        metadata={
            "thinking_enabled": use_thinking,
            "thinking_effort": thinking_effort,
            "tool_count": len(tools) if tools else 0,
        },
    ) as generation:
        async with (
            anthropic.AsyncAnthropic(
                api_key=api_key, default_headers=_anthropic_headers()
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
        generation.update(
            output={
                "content": content,
                "thinking": thinking_content,
                "tool_calls": [
                    {"name": tc.name, "arguments": tc.arguments} for tc in tool_calls
                ],
            },
            usage_details={
                "input": input_tokens,
                "output": output_tokens,
                "cache_read_input_tokens": cache_read,
                "cache_creation_input_tokens": cache_creation,
            },
            metadata={"stop_reason": stop_reason},
        )

        yield StreamChunk(
            type="response_complete",
            response=LLMResponse(
                content=content,
                tool_calls=tool_calls,
                stop_reason=stop_reason,
                raw_response=final_message,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                cache_read_tokens=cache_read,
                cache_creation_tokens=cache_creation,
                thinking=thinking_content,
                thinking_signature=thinking_signature,
            ),
        )


async def stream_openai_with_tools(
    messages: list[dict],
    tools: list[dict],
    max_tokens: int = 4096,
    config: LLMConfig | None = None,
) -> AsyncIterator[StreamChunk]:
    """Stream an OpenAI tool-calling response, reassembling fragmented tool calls by index."""
    api_key = (config.api_key if config and config.api_key else None) or OPENAI_API_KEY
    base_url = (
        config.base_url if config and config.base_url else None
    ) or OPENAI_BASE_URL
    if not OPENAI_AVAILABLE or not api_key:
        raise RuntimeError(
            "OpenAI not available. Install openai and set OPENAI_API_KEY."
        )

    model = (config.model if config and config.model else None) or OPENAI_MODEL
    reasoning_effort = (
        config.openai_reasoning_effort
        if config and config.openai_reasoning_effort is not None
        else OPENAI_REASONING_EFFORT
    )

    kwargs: dict[str, Any] = {
        "model": model,
        "messages": messages,
        "max_completion_tokens": max_tokens,
        "stream": True,
        "stream_options": {"include_usage": True},
    }
    if tools:
        kwargs["tools"] = tools
        if reasoning_effort and reasoning_effort.lower() != "off":
            kwargs["reasoning_effort"] = reasoning_effort

    with traced_generation(
        name="openai-chat-stream",
        provider="openai",
        model=model,
        input_data=messages,
        metadata={"tool_count": len(tools) if tools else 0},
    ) as generation:
        content_parts: list[str] = []
        assembled_calls: dict[int, dict[str, str]] = {}
        finish_reason = "stop"
        input_tokens = 0
        output_tokens = 0

        async with openai.AsyncOpenAI(api_key=api_key, base_url=base_url) as client:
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
            raw_args = entry["arguments"].strip() or "{}"
            try:
                parsed_args = json.loads(raw_args)
            except json.JSONDecodeError:
                parsed_args = {}
            tool_calls.append(
                ToolCall(
                    id=entry["id"] or f"call_{idx}",
                    name=entry["name"],
                    arguments=parsed_args,
                )
            )

        generation.update(
            output={
                "content": content,
                "tool_calls": [
                    {"name": tc.name, "arguments": tc.arguments} for tc in tool_calls
                ],
            },
            usage_details={"input": input_tokens, "output": output_tokens},
            metadata={"finish_reason": finish_reason},
        )

        yield StreamChunk(
            type="response_complete",
            response=LLMResponse(
                content=content,
                tool_calls=tool_calls,
                stop_reason=finish_reason,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
            ),
        )


def _should_use_openai_responses(base_url: str, api_mode: str | None) -> bool:
    """Decide whether to call OpenAI /v1/responses vs /v1/chat/completions."""
    mode = (api_mode or OPENAI_API_MODE or "auto").strip().lower()
    if mode == "responses":
        return True
    if mode in ("chat_completions", "chat", "completions"):
        return False
    # Auto mode: use Responses API on official OpenAI endpoints; fall back to
    # Chat Completions for third-party OpenAI-compatible proxies (Gemini, Ollama, etc.).
    normalized = (base_url or "").strip().lower()
    return not normalized or "api.openai.com" in normalized


async def stream_openai_responses_with_tools(
    messages: list[dict],
    system: str | list[dict[str, Any]],
    tools: list[dict],
    max_tokens: int = 4096,
    config: LLMConfig | None = None,
) -> AsyncIterator[StreamChunk]:
    """Stream an OpenAI Responses API turn with tool calling and reasoning summaries."""
    api_key = (config.api_key if config and config.api_key else None) or OPENAI_API_KEY
    base_url = (
        config.base_url if config and config.base_url else None
    ) or OPENAI_BASE_URL
    if not OPENAI_AVAILABLE or not api_key:
        raise RuntimeError(
            "OpenAI not available. Install openai and set OPENAI_API_KEY."
        )

    model = (config.model if config and config.model else None) or OPENAI_MODEL
    reasoning_effort = (
        config.openai_reasoning_effort
        if config and config.openai_reasoning_effort is not None
        else OPENAI_REASONING_EFFORT
    )
    reasoning_summary = (
        config.openai_reasoning_summary
        if config and config.openai_reasoning_summary is not None
        else OPENAI_REASONING_SUMMARY
    )

    instructions = _flatten_system_blocks(system)
    input_items = _convert_messages_to_openai_responses(messages)
    responses_tools = _convert_tools_to_openai_responses(tools) if tools else []

    kwargs: dict[str, Any] = {
        "model": model,
        "instructions": instructions,
        "input": input_items,
        "max_output_tokens": max_tokens,
        "store": False,
        "stream": True,
    }
    if responses_tools:
        kwargs["tools"] = responses_tools

    if reasoning_effort and reasoning_effort.lower() != "off":
        reasoning_cfg: dict[str, Any] = {"effort": reasoning_effort}
        if (
            reasoning_effort.lower() != "none"
            and reasoning_summary
            and reasoning_summary.lower() != "off"
        ):
            reasoning_cfg["summary"] = reasoning_summary
        kwargs["reasoning"] = reasoning_cfg

    with traced_generation(
        name="openai-responses-stream",
        provider="openai",
        model=model,
        input_data={"instructions": instructions, "input": input_items},
        metadata={
            "api_mode": "responses",
            "reasoning_effort": reasoning_effort,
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
        final_response_obj: Any = None
        cut_off = ""  # why the answer stopped before its end

        async with openai.AsyncOpenAI(api_key=api_key, base_url=base_url) as client:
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
                        raw_args = (
                            getattr(item, "arguments", "") or ""
                        ).strip() or "{}"
                        try:
                            parsed_args = json.loads(raw_args)
                        except json.JSONDecodeError:
                            parsed_args = {}
                        if call_id not in call_order:
                            call_order.append(call_id)
                        finalized_calls[call_id] = ToolCall(
                            id=call_id,
                            name=getattr(item, "name", "") or "",
                            arguments=parsed_args,
                        )

                elif ev_type in ("response.completed", "response.incomplete"):
                    resp = getattr(event, "response", None)
                    if ev_type == "response.incomplete":
                        details = getattr(resp, "incomplete_details", None)
                        cut_off = getattr(details, "reason", None) or "incomplete"
                    final_response_obj = resp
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
                raw_args = pending["arguments"].strip() or "{}"
                try:
                    parsed_args = json.loads(raw_args)
                except json.JSONDecodeError:
                    parsed_args = {}
                finalized_calls[cid] = ToolCall(
                    id=cid,
                    name=pending["name"],
                    arguments=parsed_args,
                )

        tool_calls = [
            finalized_calls[cid] for cid in call_order if cid in finalized_calls
        ]
        if tool_calls:
            stop_reason = "tool_use"
        stop_reason = cut_off or stop_reason

        content = "".join(content_parts)
        thinking = "".join(thinking_parts)

        generation.update(
            output={
                "content": content,
                "thinking": thinking,
                "tool_calls": [
                    {"name": tc.name, "arguments": tc.arguments} for tc in tool_calls
                ],
            },
            usage_details={
                "input": input_tokens,
                "output": output_tokens,
                "cache_read_input_tokens": cache_read_tokens,
            },
            metadata={"stop_reason": stop_reason},
        )

        yield StreamChunk(
            type="response_complete",
            response=LLMResponse(
                content=content,
                tool_calls=tool_calls,
                stop_reason=stop_reason,
                raw_response=final_response_obj,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                cache_read_tokens=cache_read_tokens,
                thinking=thinking,
            ),
        )


def active_provider(config: LLMConfig | None = None) -> str | None:
    """Return the provider that answers in the chat, or ``None`` without a key.

    Without its key, "anthropic" falls back to OpenAI. "openai" never falls back.
    """
    key = config.api_key if config else None
    provider = (config.provider if config else None) or PREFERRED_PROVIDER
    anthropic = ANTHROPIC_AVAILABLE and bool(key or ANTHROPIC_API_KEY)
    openai = OPENAI_AVAILABLE and bool(key or OPENAI_API_KEY)
    if anthropic and (provider == "anthropic" or (provider != "openai" and not openai)):
        return "anthropic"
    return "openai" if openai else None


def active_model() -> str | None:
    """Return the model that answers in the chat with the current settings."""
    models = {"anthropic": ANTHROPIC_MODEL, "openai": OPENAI_MODEL}
    return models.get(active_provider() or "")


async def stream_ai_response_with_tools(
    messages: list[dict],
    system_prompt: str | list[dict[str, Any]],
    tools: list[dict],
    max_tokens: int = 4096,
    enable_thinking: bool | None = None,
    config: LLMConfig | None = None,
) -> AsyncIterator[StreamChunk]:
    """Stream AI response with tool calling from the configured provider."""
    provider = active_provider(config)
    if provider == "anthropic":
        async for chunk in stream_anthropic_with_tools(
            messages=messages,
            system=system_prompt,
            tools=tools,
            max_tokens=max_tokens,
            enable_thinking=enable_thinking,
            config=config,
        ):
            yield chunk
        return

    if provider == "openai":
        base_url = (
            config.base_url if config and config.base_url else None
        ) or OPENAI_BASE_URL
        api_mode = config.openai_api_mode if config else None
        if _should_use_openai_responses(base_url, api_mode):
            async for chunk in stream_openai_responses_with_tools(
                messages=messages,
                system=system_prompt,
                tools=tools,
                max_tokens=max_tokens,
                config=config,
            ):
                yield chunk
            return

        converted_messages = _convert_messages_to_openai(messages)
        openai_messages = [
            {"role": "system", "content": _flatten_system_blocks(system_prompt)}
        ] + converted_messages
        openai_tools = _convert_tools_to_openai(tools)
        async for chunk in stream_openai_with_tools(
            messages=openai_messages,
            tools=openai_tools,
            max_tokens=max_tokens,
            config=config,
        ):
            yield chunk
        return

    raise RuntimeError(
        "No LLM provider available. Please:\n"
        "1. pip install openai anthropic python-dotenv\n"
        "2. Create .env file with OPENAI_API_KEY or ANTHROPIC_API_KEY"
    )


__all__ = [
    "ANTHROPIC_API_KEY",
    "ANTHROPIC_AVAILABLE",
    "ANTHROPIC_MODEL",
    "DEFAULT_MAX_TOKENS",
    "LLMResponse",
    "OPENAI_API_KEY",
    "OPENAI_API_MODE",
    "OPENAI_AVAILABLE",
    "OPENAI_BASE_URL",
    "OPENAI_MODEL",
    "OPENAI_REASONING_EFFORT",
    "OPENAI_REASONING_SUMMARY",
    "PREFERRED_PROVIDER",
    "THINKING_BUDGET",
    "THINKING_EFFORT",
    "TokenUsage",
    "ToolCall",
    "ToolResult",
    "_build_thinking_kwargs",
    "_convert_messages_to_openai",
    "_convert_messages_to_openai_responses",
    "_convert_tools_to_openai",
    "_convert_tools_to_openai_responses",
    "_flatten_system_blocks",
    "_should_use_openai_responses",
    "_with_single_cache_breakpoint",
    "active_model",
    "active_provider",
    "call_anthropic",
    "call_anthropic_with_tools",
    "call_openai",
    "call_openai_with_tools",
    "check_ai_available",
    "format_tool_result_for_anthropic",
    "format_tool_result_for_openai",
    "get_ai_response",
    "get_ai_response_with_usage",
    "get_ai_response_with_tools",
    "stream_anthropic_with_tools",
    "stream_openai_responses_with_tools",
    "stream_openai_with_tools",
    "stream_ai_response_with_tools",
]
