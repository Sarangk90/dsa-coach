"""Unit tests for AI client routing and payload conversion logic."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from dsa_coach.ai import client


def test_token_usage_properties_and_display():
    usage = client.TokenUsage(
        input_tokens=150000, output_tokens=5000, context_limit=200000
    )

    assert usage.total_tokens == 155000
    assert usage.percentage_used == 75.0
    assert usage.is_warning_threshold is True
    assert usage.format_display() == "150,000/200,000 (75.0%)"


def test_token_usage_percentage_and_display_include_cache_tokens():
    """Once caching is on, `input_tokens` is only the uncached remainder.

    percentage_used/format_display must include cache_read_tokens and
    cache_creation_tokens too, or the context-window warning would silently
    under-report real usage after prompt caching is enabled.
    """
    usage = client.TokenUsage(
        input_tokens=2000,
        output_tokens=500,
        cache_read_tokens=17000,
        cache_creation_tokens=1000,
        context_limit=200000,
    )

    # total prompt size = input (2000) + cache_read (17000) + cache_creation (1000) = 20000
    assert usage.percentage_used == 10.0
    assert usage.format_display() == "20,000/200,000 (10.0%)"


def test_flatten_system_blocks_handles_str_and_list():
    assert client._flatten_system_blocks("plain string") == "plain string"  # noqa: SLF001
    assert (
        client._flatten_system_blocks(  # noqa: SLF001
            [
                {"type": "text", "text": "static part"},
                {"type": "text", "text": "dynamic part"},
            ]
        )
        == "static part\n\ndynamic part"
    )


def test_check_ai_available_prefers_anthropic_then_openai(monkeypatch):
    monkeypatch.setattr(client, "PREFERRED_PROVIDER", "anthropic")
    monkeypatch.setattr(client, "ANTHROPIC_AVAILABLE", True)
    monkeypatch.setattr(client, "ANTHROPIC_API_KEY", "anthropic-key")
    monkeypatch.setattr(client, "OPENAI_AVAILABLE", True)
    monkeypatch.setattr(client, "OPENAI_API_KEY", "openai-key")
    assert client.check_ai_available() == (True, "Anthropic API available")

    monkeypatch.setattr(client, "ANTHROPIC_AVAILABLE", False)
    monkeypatch.setattr(client, "ANTHROPIC_API_KEY", None)
    assert client.check_ai_available() == (True, "OpenAI API available")


def test_get_ai_response_routes_to_openai_with_system_message(monkeypatch):
    monkeypatch.setattr(client, "PREFERRED_PROVIDER", "openai")
    monkeypatch.setattr(client, "OPENAI_AVAILABLE", True)
    monkeypatch.setattr(client, "OPENAI_API_KEY", "key")
    monkeypatch.setattr(client, "ANTHROPIC_AVAILABLE", False)
    monkeypatch.setattr(client, "ANTHROPIC_API_KEY", None)

    captured = {}

    def fake_call_openai(messages, max_tokens):
        captured["messages"] = messages
        captured["max_tokens"] = max_tokens
        return "openai response"

    monkeypatch.setattr(client, "call_openai", fake_call_openai)

    result = client.get_ai_response(
        user_message="hello",
        system_prompt="system prompt",
        max_tokens=321,
        conversation_history=[{"role": "assistant", "content": "prior"}],
    )

    assert result == "openai response"
    assert captured["max_tokens"] == 321
    assert captured["messages"][0] == {"role": "system", "content": "system prompt"}
    assert captured["messages"][-1] == {"role": "user", "content": "hello"}


def test_get_ai_response_raises_when_no_provider_available(monkeypatch):
    monkeypatch.setattr(client, "PREFERRED_PROVIDER", "anthropic")
    monkeypatch.setattr(client, "OPENAI_AVAILABLE", False)
    monkeypatch.setattr(client, "OPENAI_API_KEY", None)
    monkeypatch.setattr(client, "ANTHROPIC_AVAILABLE", False)
    monkeypatch.setattr(client, "ANTHROPIC_API_KEY", None)

    with pytest.raises(RuntimeError, match="No LLM provider available"):
        client.get_ai_response("hi", "system")


@pytest.mark.asyncio
async def test_get_ai_response_with_tools_openai_conversion_path(monkeypatch):
    monkeypatch.setattr(client, "PREFERRED_PROVIDER", "openai")
    monkeypatch.setattr(client, "OPENAI_AVAILABLE", True)
    monkeypatch.setattr(client, "OPENAI_API_KEY", "key")
    monkeypatch.setattr(client, "ANTHROPIC_AVAILABLE", False)
    monkeypatch.setattr(client, "ANTHROPIC_API_KEY", None)

    captured = {}

    async def fake_call_openai_with_tools(
        messages, tools, max_tokens, reasoning_effort=None
    ):
        captured["effort"] = reasoning_effort
        captured["messages"] = messages
        captured["tools"] = tools
        captured["max_tokens"] = max_tokens
        return client.LLMResponse(content="ok")

    monkeypatch.setattr(client, "call_openai_with_tools", fake_call_openai_with_tools)

    response = await client.get_ai_response_with_tools(
        reasoning_effort="low",
        messages=[
            {"role": "user", "content": "hello"},
            {
                "role": "assistant",
                "content": [
                    {"type": "text", "text": "working"},
                    {
                        "type": "tool_use",
                        "id": "call_1",
                        "name": "get_dashboard",
                        "input": {"foo": "bar"},
                    },
                ],
            },
        ],
        system_prompt="system",
        tools=[
            {
                "name": "get_dashboard",
                "description": "dash",
                "input_schema": {"type": "object", "properties": {}},
            }
        ],
        max_tokens=200,
    )

    assert captured["effort"] == "low"
    assert response.content == "ok"
    assert captured["messages"][0] == {"role": "system", "content": "system"}
    assert captured["messages"][1]["role"] == "user"
    assert captured["messages"][2]["role"] == "assistant"
    assert (
        captured["messages"][2]["tool_calls"][0]["function"]["name"] == "get_dashboard"
    )
    assert captured["tools"][0]["type"] == "function"
    assert captured["max_tokens"] == 200


@pytest.mark.asyncio
async def test_get_ai_response_with_tools_flattens_system_blocks_for_openai(
    monkeypatch,
):
    """The OpenAI path has no prompt-caching concept, so cache_control blocks
    built for Anthropic must be flattened into a plain system string."""
    monkeypatch.setattr(client, "PREFERRED_PROVIDER", "openai")
    monkeypatch.setattr(client, "OPENAI_AVAILABLE", True)
    monkeypatch.setattr(client, "OPENAI_API_KEY", "key")
    monkeypatch.setattr(client, "ANTHROPIC_AVAILABLE", False)
    monkeypatch.setattr(client, "ANTHROPIC_API_KEY", None)

    captured = {}

    async def fake_call_openai_with_tools(
        messages, tools, max_tokens, reasoning_effort=None
    ):
        captured["effort"] = reasoning_effort
        captured["messages"] = messages
        return client.LLMResponse(content="ok")

    monkeypatch.setattr(client, "call_openai_with_tools", fake_call_openai_with_tools)

    system_blocks = [
        {
            "type": "text",
            "text": "static part",
            "cache_control": {"type": "ephemeral"},
        },
        {
            "type": "text",
            "text": "dynamic part",
            "cache_control": {"type": "ephemeral"},
        },
    ]

    await client.get_ai_response_with_tools(
        messages=[{"role": "user", "content": "hello"}],
        system_prompt=system_blocks,
        tools=[],
    )

    assert captured["effort"] is None
    assert captured["messages"][0] == {
        "role": "system",
        "content": "static part\n\ndynamic part",
    }


def test_convert_tools_to_openai_and_messages_to_openai():
    converted_tools = client._convert_tools_to_openai(  # noqa: SLF001 - testing helper
        [
            {
                "name": "list_patterns",
                "description": "List patterns",
                "input_schema": {
                    "type": "object",
                    "properties": {"mode": {"type": "string"}},
                },
            },
            {"name": "empty_schema_tool"},
        ]
    )
    assert converted_tools[0]["function"]["name"] == "list_patterns"
    assert converted_tools[1]["function"]["parameters"]["type"] == "object"

    converted_messages = client._convert_messages_to_openai(  # noqa: SLF001 - testing helper
        [
            {
                "role": "assistant",
                "content": [
                    {"type": "text", "text": "I called a tool"},
                    {
                        "type": "tool_use",
                        "id": "t1",
                        "name": "list_patterns",
                        "input": {"mode": "fast_track"},
                    },
                ],
            },
            {
                "role": "user",
                "content": [
                    {
                        "type": "tool_result",
                        "tool_use_id": "t1",
                        "content": '{"ok":true}',
                    }
                ],
            },
        ]
    )
    assert converted_messages[0]["role"] == "assistant"
    assert converted_messages[0]["tool_calls"][0]["id"] == "t1"
    assert converted_messages[1]["role"] == "tool"
    assert converted_messages[1]["tool_call_id"] == "t1"


def test_build_thinking_kwargs_enabled_uses_adaptive_mode(monkeypatch):
    monkeypatch.setattr(client, "THINKING_EFFORT", None)

    kwargs = client._build_thinking_kwargs(use_thinking=True)

    assert kwargs == {"thinking": {"type": "adaptive"}}


def test_build_thinking_kwargs_includes_effort_when_configured(monkeypatch):
    monkeypatch.setattr(client, "THINKING_EFFORT", "medium")

    kwargs = client._build_thinking_kwargs(use_thinking=True)

    assert kwargs == {
        "thinking": {"type": "adaptive"},
        "output_config": {"effort": "medium"},
    }


def test_build_thinking_kwargs_disabled_is_explicit():
    kwargs = client._build_thinking_kwargs(use_thinking=False)

    assert kwargs == {"thinking": {"type": "disabled"}}


@pytest.mark.asyncio
async def test_call_anthropic_with_tools_sends_adaptive_thinking(monkeypatch):
    monkeypatch.setattr(client, "ANTHROPIC_AVAILABLE", True)
    monkeypatch.setattr(client, "ANTHROPIC_API_KEY", "key")
    monkeypatch.setattr(client, "ANTHROPIC_MODEL", "claude-sonnet-5")
    monkeypatch.setattr(client, "THINKING_BUDGET", 10000)

    calls: list[dict] = []

    class FakeMessages:
        async def create(self, **kwargs):
            calls.append(kwargs)
            return SimpleNamespace(
                content=[SimpleNamespace(type="text", text="hello")],
                stop_reason="end_turn",
                usage=SimpleNamespace(input_tokens=5, output_tokens=5),
            )

    class FakeClient:
        def __init__(self, *args, **kwargs):
            self.messages = FakeMessages()

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc_info):
            return None

    monkeypatch.setattr(client.anthropic, "AsyncAnthropic", FakeClient)

    response = await client.call_anthropic_with_tools(
        messages=[{"role": "user", "content": "hi"}],
        system="sys",
        tools=[],
    )

    assert response.content == "hello"
    assert len(calls) == 1
    assert calls[0]["thinking"] == {"type": "adaptive"}


@pytest.mark.asyncio
async def test_call_anthropic_with_tools_disables_thinking_when_requested(monkeypatch):
    monkeypatch.setattr(client, "ANTHROPIC_AVAILABLE", True)
    monkeypatch.setattr(client, "ANTHROPIC_API_KEY", "key")
    monkeypatch.setattr(client, "ANTHROPIC_MODEL", "claude-sonnet-5")

    calls: list[dict] = []

    class FakeMessages:
        async def create(self, **kwargs):
            calls.append(kwargs)
            return SimpleNamespace(
                content=[SimpleNamespace(type="text", text="hello")],
                stop_reason="end_turn",
                usage=SimpleNamespace(input_tokens=5, output_tokens=5),
            )

    class FakeClient:
        def __init__(self, *args, **kwargs):
            self.messages = FakeMessages()

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc_info):
            return None

    monkeypatch.setattr(client.anthropic, "AsyncAnthropic", FakeClient)

    await client.call_anthropic_with_tools(
        messages=[{"role": "user", "content": "hi"}],
        system="sys",
        tools=[],
        enable_thinking=False,
    )

    assert calls[0]["thinking"] == {"type": "disabled"}


@pytest.mark.asyncio
async def test_call_anthropic_with_tools_passes_system_blocks_through_unchanged(
    monkeypatch,
):
    """cache_control-tagged system blocks (from get_agent_system_blocks) must
    reach messages.create() byte-for-byte, or Anthropic's prompt cache never
    engages."""
    monkeypatch.setattr(client, "ANTHROPIC_AVAILABLE", True)
    monkeypatch.setattr(client, "ANTHROPIC_API_KEY", "key")
    monkeypatch.setattr(client, "ANTHROPIC_MODEL", "claude-sonnet-5")

    calls: list[dict] = []

    class FakeMessages:
        async def create(self, **kwargs):
            calls.append(kwargs)
            return SimpleNamespace(
                content=[SimpleNamespace(type="text", text="hello")],
                stop_reason="end_turn",
                usage=SimpleNamespace(input_tokens=5, output_tokens=5),
            )

    class FakeClient:
        def __init__(self, *args, **kwargs):
            self.messages = FakeMessages()

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc_info):
            return None

    monkeypatch.setattr(client.anthropic, "AsyncAnthropic", FakeClient)

    system_blocks = [
        {"type": "text", "text": "static", "cache_control": {"type": "ephemeral"}},
        {"type": "text", "text": "dynamic", "cache_control": {"type": "ephemeral"}},
    ]

    await client.call_anthropic_with_tools(
        messages=[{"role": "user", "content": "hi"}],
        system=system_blocks,
        tools=[],
    )

    assert calls[0]["system"] == system_blocks


def _make_fake_openai(monkeypatch, calls: list[dict]) -> None:
    """Route openai.AsyncOpenAI() to a fake capturing chat.completions.create kwargs."""

    class FakeCompletions:
        async def create(self, **kwargs):
            calls.append(kwargs)
            return SimpleNamespace(
                choices=[
                    SimpleNamespace(
                        message=SimpleNamespace(content="ok", tool_calls=None),
                        finish_reason="stop",
                    )
                ],
                usage=SimpleNamespace(prompt_tokens=3, completion_tokens=2),
            )

    class FakeChat:
        completions = FakeCompletions()

    class FakeClient:
        def __init__(self, *args, **kwargs):
            self.chat = FakeChat()

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc_info):
            return None

    monkeypatch.setattr(client.openai, "AsyncOpenAI", FakeClient)


OPENAI_TEST_TOOLS = [
    {"type": "function", "function": {"name": "get_dashboard", "parameters": {}}}
]


@pytest.mark.asyncio
async def test_call_openai_with_tools_sends_reasoning_effort_none_by_default(
    monkeypatch,
):
    """Latest reasoning models (e.g. gpt-5.6-luna) 400 on /v1/chat/completions
    when function tools are combined with their server-side default
    reasoning_effort. The API's own error message prescribes explicitly
    sending reasoning_effort='none', so the client must do that by default."""
    monkeypatch.setattr(client, "OPENAI_AVAILABLE", True)
    monkeypatch.setattr(client, "OPENAI_API_KEY", "key")
    monkeypatch.setattr(client, "OPENAI_REASONING_EFFORT", "none")

    calls: list[dict] = []
    _make_fake_openai(monkeypatch, calls)

    await client.call_openai_with_tools(
        messages=[{"role": "user", "content": "hi"}],
        tools=OPENAI_TEST_TOOLS,
    )

    assert calls[0]["reasoning_effort"] == "none"


@pytest.mark.asyncio
async def test_call_openai_with_tools_reasoning_effort_is_configurable(monkeypatch):
    monkeypatch.setattr(client, "OPENAI_AVAILABLE", True)
    monkeypatch.setattr(client, "OPENAI_API_KEY", "key")
    monkeypatch.setattr(client, "OPENAI_REASONING_EFFORT", "low")

    calls: list[dict] = []
    _make_fake_openai(monkeypatch, calls)

    await client.call_openai_with_tools(
        messages=[{"role": "user", "content": "hi"}],
        tools=OPENAI_TEST_TOOLS,
    )

    assert calls[0]["reasoning_effort"] == "low"


@pytest.mark.asyncio
async def test_call_openai_with_tools_omits_reasoning_effort_when_off(monkeypatch):
    """'off' must omit the parameter entirely, for older models that reject
    unknown request fields."""
    monkeypatch.setattr(client, "OPENAI_AVAILABLE", True)
    monkeypatch.setattr(client, "OPENAI_API_KEY", "key")
    monkeypatch.setattr(client, "OPENAI_REASONING_EFFORT", "off")

    calls: list[dict] = []
    _make_fake_openai(monkeypatch, calls)

    await client.call_openai_with_tools(
        messages=[{"role": "user", "content": "hi"}],
        tools=OPENAI_TEST_TOOLS,
    )

    assert "reasoning_effort" not in calls[0]


@pytest.mark.asyncio
async def test_call_openai_with_tools_omits_reasoning_effort_without_tools(
    monkeypatch,
):
    """The 400 only triggers with function tools attached; tool-less calls
    should keep the model's server-side default reasoning behavior."""
    monkeypatch.setattr(client, "OPENAI_AVAILABLE", True)
    monkeypatch.setattr(client, "OPENAI_API_KEY", "key")
    monkeypatch.setattr(client, "OPENAI_REASONING_EFFORT", "none")

    calls: list[dict] = []
    _make_fake_openai(monkeypatch, calls)

    await client.call_openai_with_tools(
        messages=[{"role": "user", "content": "hi"}],
        tools=[],
    )

    assert "reasoning_effort" not in calls[0]


def _count_cache_control_markers(messages: list[dict]) -> int:
    """Count cache_control markers across all content blocks of all messages."""
    total = 0
    for msg in messages:
        content = msg.get("content")
        if isinstance(content, list):
            total += sum(
                1
                for block in content
                if isinstance(block, dict) and "cache_control" in block
            )
    return total


def test_with_single_cache_breakpoint_marks_last_block_of_last_message():
    messages = [
        {"role": "user", "content": "hi"},
        {"role": "assistant", "content": "hello"},
        {"role": "user", "content": "how does binary search work?"},
    ]

    result = client._with_single_cache_breakpoint(messages)  # noqa: SLF001

    assert _count_cache_control_markers(result) == 1
    last_content = result[-1]["content"]
    assert isinstance(last_content, list)
    assert last_content[-1]["cache_control"] == {"type": "ephemeral"}
    assert last_content[-1]["text"] == "how does binary search work?"


def test_with_single_cache_breakpoint_marks_last_block_when_content_is_blocks():
    messages = [
        {
            "role": "assistant",
            "content": [
                {"type": "text", "text": "thinking..."},
                {"type": "tool_use", "id": "t1", "name": "get_hint", "input": {}},
            ],
        }
    ]

    result = client._with_single_cache_breakpoint(messages)  # noqa: SLF001

    assert _count_cache_control_markers(result) == 1
    assert "cache_control" not in result[0]["content"][0]
    assert result[0]["content"][-1]["cache_control"] == {"type": "ephemeral"}


def test_with_single_cache_breakpoint_strips_stale_markers_from_earlier_messages():
    """Simulates a leftover marker from a previous call - must be removed, not
    just added to, or breakpoints accumulate past Anthropic's max of 4."""
    messages = [
        {
            "role": "user",
            "content": [
                {
                    "type": "text",
                    "text": "stale turn",
                    "cache_control": {"type": "ephemeral"},
                }
            ],
        },
        {"role": "assistant", "content": "reply"},
        {"role": "user", "content": "new turn"},
    ]

    result = client._with_single_cache_breakpoint(messages)  # noqa: SLF001

    assert _count_cache_control_markers(result) == 1
    assert "cache_control" not in result[0]["content"][0]


def test_with_single_cache_breakpoint_does_not_mutate_input():
    original_block = {"type": "text", "text": "hi"}
    messages = [{"role": "user", "content": [original_block]}]

    client._with_single_cache_breakpoint(messages)  # noqa: SLF001

    assert "cache_control" not in messages[0]["content"][0]
    assert messages[0]["content"][0] is original_block


def test_with_single_cache_breakpoint_handles_empty_messages():
    assert client._with_single_cache_breakpoint([]) == []  # noqa: SLF001


def test_with_single_cache_breakpoint_never_accumulates_across_simulated_tool_loop():
    """Regression guard for the accumulation bug: simulates the real
    tool-orchestration loop appending new messages every iteration and
    re-marking before each call. Total markers must stay at exactly 1,
    never growing past Anthropic's 4-breakpoint-per-request limit."""
    messages: list[dict] = [{"role": "user", "content": "start a quest"}]

    for i in range(5):  # max_tool_iterations in SDKCoachAgent
        marked = client._with_single_cache_breakpoint(messages)  # noqa: SLF001
        assert _count_cache_control_markers(marked) == 1

        # Simulate the tool loop appending an assistant + tool-result turn,
        # mirroring SDKCoachAgent._run_turn (messages.append(...) x2 per iteration).
        messages = [
            *marked,
            {
                "role": "assistant",
                "content": [
                    {"type": "tool_use", "id": f"t{i}", "name": "get_hint", "input": {}}
                ],
            },
            {
                "role": "user",
                "content": [
                    {"type": "tool_result", "tool_use_id": f"t{i}", "content": "ok"}
                ],
            },
        ]

    final = client._with_single_cache_breakpoint(messages)  # noqa: SLF001
    assert _count_cache_control_markers(final) == 1


def test_format_tool_result_helpers():
    results = [
        client.ToolResult(tool_use_id="x1", content="ok", is_error=False),
        client.ToolResult(tool_use_id="x2", content="boom", is_error=True),
    ]

    anthropic = client.format_tool_result_for_anthropic(results)
    assert anthropic[0]["type"] == "tool_result"
    assert anthropic[1]["is_error"] is True

    openai = client.format_tool_result_for_openai(results)
    assert openai == [
        {"role": "tool", "tool_call_id": "x1", "content": "ok"},
        {"role": "tool", "tool_call_id": "x2", "content": "boom"},
    ]


@pytest.mark.asyncio
async def test_call_openai_with_tools_passes_configured_base_url(monkeypatch):
    """Regression: call_openai_with_tools must honor OPENAI_BASE_URL like call_openai."""
    captured: dict = {}

    class FakeCompletions:
        async def create(self, **kwargs):
            return SimpleNamespace(
                choices=[
                    SimpleNamespace(
                        message=SimpleNamespace(content="ok", tool_calls=None),
                        finish_reason="stop",
                    )
                ],
                usage=SimpleNamespace(prompt_tokens=1, completion_tokens=1),
            )

    class FakeOpenAI:
        def __init__(self, *, api_key=None, base_url=None):
            captured["api_key"] = api_key
            captured["base_url"] = base_url
            self.chat = SimpleNamespace(completions=FakeCompletions())

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc_info):
            return None

    monkeypatch.setattr(client, "OPENAI_AVAILABLE", True)
    monkeypatch.setattr(client, "OPENAI_API_KEY", "test-key")
    monkeypatch.setattr(client, "OPENAI_BASE_URL", "https://proxy.example.com/v1")
    monkeypatch.setattr(client, "openai", SimpleNamespace(AsyncOpenAI=FakeOpenAI))

    resp = await client.call_openai_with_tools(
        messages=[{"role": "user", "content": "hi"}],
        tools=[],
    )

    assert resp.content == "ok"
    assert captured["base_url"] == "https://proxy.example.com/v1"
