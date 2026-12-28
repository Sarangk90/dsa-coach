"""Unit tests for AI client routing and payload conversion logic."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from dsa_coach.ai import client
from dsa_coach.ai.formatting import ToolResult, format_tool_result_for_anthropic


def test_token_usage_percentage():
    usage = client.TokenUsage(
        input_tokens=150000, output_tokens=5000, context_limit=200000
    )

    assert usage.percentage_used == 75.0


def test_token_usage_percentage_includes_cache_tokens():
    """Once caching is on, `input_tokens` is only the uncached remainder.

    percentage_used must include cache_read_tokens and cache_creation_tokens
    too, or it would silently under-report real usage with prompt caching.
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


CASES = ["anthropic", "openai-responses", "openai-chat"]
TOOL = {"name": "get_dashboard", "input_schema": {"type": "object", "properties": {}}}


@pytest.fixture
def ask(monkeypatch):
    """Ask a fake provider, and return its request and the last chunk."""
    sent: dict = {}

    class Stream:
        def __init__(self, events, final=None):
            self.events, self.final = events, final

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            return False

        async def __aiter__(self):
            for event in self.events:
                yield event

        async def get_final_message(self):
            return self.final

    class FakeClient(Stream):
        def __init__(self, **kwargs):
            super().__init__([])
            sent["client"] = kwargs
            self.messages = SimpleNamespace(stream=self.anthropic)
            self.responses = SimpleNamespace(create=self.responses_api)
            self.chat = SimpleNamespace(
                completions=SimpleNamespace(create=self.chat_api)
            )

        def anthropic(self, **kwargs):
            sent.update(kwargs)
            block = SimpleNamespace(type="text", text="hello")
            final = SimpleNamespace(content=[block], stop_reason="end_turn", usage=None)
            return Stream([], final)

        async def responses_api(self, **kwargs):
            sent.update(kwargs)
            return Stream(
                [SimpleNamespace(type="response.output_text.delta", delta="hello")]
            )

        async def chat_api(self, **kwargs):
            sent.update(kwargs)
            delta = SimpleNamespace(content="hello", tool_calls=None)
            choice = SimpleNamespace(delta=delta, finish_reason="stop")
            return Stream([SimpleNamespace(choices=[choice], usage=None)])

    fake = SimpleNamespace(AsyncAnthropic=FakeClient, AsyncOpenAI=FakeClient)
    monkeypatch.setattr(client, "anthropic", fake)
    monkeypatch.setattr(client, "openai", fake)
    for name in ("ANTHROPIC", "OPENAI"):
        monkeypatch.setattr(client, f"{name}_AVAILABLE", True)
        monkeypatch.setattr(client, f"{name}_API_KEY", "key")
    monkeypatch.setattr(client, "OPENAI_BASE_URL", "https://api.openai.com/v1")
    monkeypatch.setattr(client, "THINKING_BUDGET", 10000)
    monkeypatch.setattr(client, "THINKING_EFFORT", None)
    monkeypatch.setattr(client, "OPENAI_REASONING_EFFORT", "none")
    monkeypatch.setattr(client, "OPENAI_REASONING_SUMMARY", "auto")

    def use(case):
        provider, _, mode = case.partition("-")
        monkeypatch.setattr(client, "PREFERRED_PROVIDER", provider)
        mode = {"chat": "chat_completions"}.get(mode, "auto")
        monkeypatch.setattr(client, "OPENAI_API_MODE", mode)

    async def stream(case, system="system", tools=(), **config):
        use(case)
        chunks = client.stream_ai_response_with_tools(
            messages=[{"role": "user", "content": "hi"}],
            system_prompt=system,
            tools=list(tools),
            config=client.LLMConfig(**config),
        )
        last = [chunk async for chunk in chunks][-1]
        assert last.response.content == "hello"
        return sent

    return SimpleNamespace(stream=stream, use=use, sent=sent)


@pytest.mark.parametrize("case", CASES)
async def test_a_single_answer_uses_the_stream_of_the_chat(ask, case):
    """Takeaways and the debrief: one question, no tools and no extra thinking."""
    ask.use(case)
    answer = await client.get_ai_response("question", "system", max_tokens=321)
    assert answer == "hello"
    sent = ask.sent
    limit = sent.get("max_tokens") or sent.get("max_output_tokens")
    assert (limit or sent["max_completion_tokens"]) == 321
    assert "question" in str(sent.get("messages") or sent["input"])
    assert "system" in str(sent)
    # OpenAI models keep their own default, as "none" is refused by some of them.
    assert not {"tools", "reasoning", "reasoning_effort"} & set(sent)
    if case == "anthropic":
        assert sent["thinking"] == {"type": "disabled"}


async def test_a_single_answer_needs_a_provider(ask, monkeypatch):
    monkeypatch.setattr(client, "OPENAI_API_KEY", None)
    monkeypatch.setattr(client, "ANTHROPIC_API_KEY", None)
    with pytest.raises(RuntimeError, match="No LLM provider available"):
        await client.get_ai_response("hi", "system")


async def test_system_blocks_keep_their_cache_marks_only_for_anthropic(ask):
    """Anthropic's prompt cache needs the blocks as they are. OpenAI has no marks."""
    mark = {"type": "ephemeral"}
    blocks = [
        {"type": "text", "text": "static", "cache_control": mark},
        {"type": "text", "text": "dynamic", "cache_control": mark},
    ]
    assert (await ask.stream("anthropic", blocks))["system"] == blocks
    sent = await ask.stream("openai-responses", blocks)
    assert sent["instructions"] == "static\n\ndynamic"
    sent = await ask.stream("openai-chat", blocks)
    assert sent["messages"][0] == {"role": "system", "content": "static\n\ndynamic"}


async def test_anthropic_thinks_unless_it_is_turned_off(ask):
    sent = await ask.stream("anthropic")
    assert (sent["thinking"], sent["max_tokens"]) == ({"type": "adaptive"}, 14096)
    assert "output_config" not in sent
    sent = await ask.stream("anthropic", thinking_effort="medium")
    assert sent["output_config"] == {"effort": "medium"}
    for off in ({"enable_thinking": False}, {"thinking_budget": 0}):
        sent = await ask.stream("anthropic", **off)
        assert (sent["thinking"], sent["max_tokens"]) == ({"type": "disabled"}, 4096)


async def test_openai_chat_sends_the_effort_only_with_tools(ask):
    """Reasoning models refuse a tool call in this API without an explicit effort."""
    sent = await ask.stream("openai-chat", tools=[TOOL])
    assert sent["reasoning_effort"] == "none"
    assert sent["tools"][0]["type"] == "function"
    config = {"openai_reasoning_effort": "low"}
    sent = await ask.stream("openai-chat", tools=[TOOL], **config)
    assert sent["reasoning_effort"] == "low"


@pytest.mark.parametrize("case", ["openai-responses", "openai-chat"])
async def test_openai_effort_off_sends_no_setting(ask, case):
    """Older models refuse a request with a setting that they do not know."""
    sent = await ask.stream(case, tools=[TOOL], openai_reasoning_effort="off")
    assert not {"reasoning", "reasoning_effort"} & set(sent)


async def test_openai_chat_without_tools_keeps_the_default_of_the_model(ask):
    assert "reasoning_effort" not in await ask.stream("openai-chat")


async def test_openai_uses_the_configured_address(ask, monkeypatch):
    monkeypatch.setattr(client, "OPENAI_BASE_URL", "https://proxy.example.com/v1")
    sent = await ask.stream("openai-responses")
    assert sent["client"]["base_url"] == "https://proxy.example.com/v1"
    assert "messages" in sent  # an address of another company gets the chat API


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


def test_format_tool_results_for_the_next_message():
    results = [
        ToolResult(tool_use_id="x1", content="ok", is_error=False),
        ToolResult(tool_use_id="x2", content="boom", is_error=True),
    ]
    blocks = format_tool_result_for_anthropic(results)
    assert blocks[0]["type"] == "tool_result"
    assert blocks[1]["is_error"] is True
