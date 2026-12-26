"""TDD tests for OpenAI Responses API streaming, payload formatting, and provider checks."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from dsa_coach.ai import client
from dsa_coach.ai.formatting import (
    _convert_messages_to_openai_responses,
    _convert_tools_to_openai_responses,
)


def test_check_ai_available_honors_preferred_provider_openai(monkeypatch):
    """When LLM_PROVIDER=openai and both keys exist, report OpenAI instead of Anthropic."""
    monkeypatch.setattr(client, "PREFERRED_PROVIDER", "openai")
    monkeypatch.setattr(client, "ANTHROPIC_AVAILABLE", True)
    monkeypatch.setattr(client, "ANTHROPIC_API_KEY", "anthropic-key")
    monkeypatch.setattr(client, "OPENAI_AVAILABLE", True)
    monkeypatch.setattr(client, "OPENAI_API_KEY", "openai-key")

    assert client.check_ai_available() == (True, "OpenAI API available")


def test_convert_tools_to_openai_responses_sets_non_strict_function_shape():
    tools = [
        {
            "name": "record_review",
            "description": "Log a spaced-repetition review",
            "input_schema": {
                "type": "object",
                "properties": {"quest_id": {"type": "string"}},
                "required": ["quest_id"],
            },
        },
        {"name": "get_dashboard"},
    ]

    converted = _convert_tools_to_openai_responses(tools)

    assert len(converted) == 2
    assert converted[0] == {
        "type": "function",
        "name": "record_review",
        "description": "Log a spaced-repetition review",
        "parameters": {
            "type": "object",
            "properties": {"quest_id": {"type": "string"}},
            "required": ["quest_id"],
        },
        "strict": False,
    }
    assert converted[1]["name"] == "get_dashboard"
    assert converted[1]["parameters"] == {"type": "object", "properties": {}}
    assert converted[1]["strict"] is False


def test_convert_messages_to_openai_responses_handles_tool_roundtrip_and_skips_thinking():
    messages = [
        {"role": "user", "content": "Log my Two Sum review."},
        {
            "role": "assistant",
            "content": [
                {
                    "type": "thinking",
                    "thinking": "Internal thought",
                    "signature": "sig",
                },
                {"type": "text", "text": "Logging your review now."},
                {
                    "type": "tool_use",
                    "id": "call_abc",
                    "name": "record_review",
                    "input": {"quest_id": "two_sum", "success": True},
                },
            ],
        },
        {
            "role": "user",
            "content": [
                {
                    "type": "tool_result",
                    "tool_use_id": "call_abc",
                    "content": '{"ok": true}',
                }
            ],
        },
    ]

    items = _convert_messages_to_openai_responses(messages)

    assert items == [
        {"role": "user", "content": "Log my Two Sum review."},
        {"role": "assistant", "content": "Logging your review now."},
        {
            "type": "function_call",
            "call_id": "call_abc",
            "name": "record_review",
            "arguments": '{"quest_id": "two_sum", "success": true}',
        },
        {
            "type": "function_call_output",
            "call_id": "call_abc",
            "output": '{"ok": true}',
        },
    ]


@pytest.mark.asyncio
async def test_stream_openai_responses_emits_reasoning_text_tool_calls_and_cached_usage(
    monkeypatch,
):
    """Responses API streaming yields thinking_delta, text_delta, tool calls, and cached tokens."""
    captured_kwargs: dict = {}

    stream_events = [
        SimpleNamespace(
            type="response.reasoning_summary_text.delta",
            delta="Checking invariant ",
        ),
        SimpleNamespace(
            type="response.reasoning_summary_text.delta",
            delta="before logging.",
        ),
        SimpleNamespace(
            type="response.output_text.delta",
            delta="Logging ",
        ),
        SimpleNamespace(
            type="response.output_text.delta",
            delta="your review.",
        ),
        SimpleNamespace(
            type="response.output_item.done",
            item=SimpleNamespace(
                type="function_call",
                call_id="call_resp_1",
                name="record_review",
                arguments='{"quest_id": "two_sum", "success": true}',
            ),
        ),
        SimpleNamespace(
            type="response.completed",
            response=SimpleNamespace(
                status="completed",
                usage=SimpleNamespace(
                    input_tokens=320,
                    output_tokens=48,
                    input_tokens_details=SimpleNamespace(cached_tokens=180),
                ),
            ),
        ),
    ]

    async def _aiter_events():
        for ev in stream_events:
            yield ev

    class _FakeAsyncOpenAI:
        def __init__(self, **kwargs):
            self.responses = SimpleNamespace(create=self._create)

        async def _create(self, **kwargs):
            captured_kwargs.update(kwargs)
            return _aiter_events()

        async def __aenter__(self):
            return self

        async def __aexit__(self, _exc_type, _exc, _tb):
            return False

    monkeypatch.setattr(client, "OPENAI_AVAILABLE", True)
    monkeypatch.setattr(client, "OPENAI_API_KEY", "test-openai-key")
    monkeypatch.setattr(client, "openai", SimpleNamespace(AsyncOpenAI=_FakeAsyncOpenAI))

    cfg = client.LLMConfig(
        provider="openai",
        model="gpt-6.3-astra",
        openai_reasoning_effort="low",
        openai_api_mode="responses",
    )
    chunks = [
        c
        async for c in client.stream_ai_response_with_tools(
            messages=[{"role": "user", "content": "Log Two Sum"}],
            system_prompt=[
                {"type": "text", "text": "Core persona."},
                {"type": "text", "text": "Dynamic context."},
            ],
            tools=[
                {
                    "name": "record_review",
                    "description": "Record a review",
                    "input_schema": {"type": "object", "properties": {}},
                }
            ],
            config=cfg,
        )
    ]

    assert "".join(c.text for c in chunks if c.type == "thinking_delta") == (
        "Checking invariant before logging."
    )
    assert "".join(c.text for c in chunks if c.type == "text_delta") == (
        "Logging your review."
    )
    completes = [c for c in chunks if c.type == "response_complete"]
    assert len(completes) == 1
    resp = completes[0].response
    assert resp is not None
    assert resp.content == "Logging your review."
    assert resp.thinking == "Checking invariant before logging."
    assert resp.stop_reason == "tool_use"
    assert len(resp.tool_calls) == 1
    assert resp.tool_calls[0].id == "call_resp_1"
    assert resp.tool_calls[0].name == "record_review"
    assert resp.tool_calls[0].arguments == {"quest_id": "two_sum", "success": True}
    # OpenAI reports input_tokens=320 including cached_tokens=180; client normalizes
    # input_tokens to the uncached remainder (140) so TokenUsage does not double-count.
    assert resp.input_tokens == 140
    assert resp.output_tokens == 48
    assert resp.cache_read_tokens == 180
    assert resp.input_tokens + resp.cache_read_tokens == 320

    assert captured_kwargs["model"] == "gpt-6.3-astra"
    assert captured_kwargs["instructions"] == "Core persona.\n\nDynamic context."
    assert captured_kwargs["store"] is False
    assert captured_kwargs["stream"] is True
    assert captured_kwargs["reasoning"] == {"effort": "low", "summary": "auto"}
    assert captured_kwargs["tools"][0]["strict"] is False


@pytest.mark.asyncio
async def test_stream_ai_response_auto_routes_custom_base_url_to_chat_completions(
    monkeypatch,
):
    """Auto mode uses chat_completions for third-party base URLs and responses for api.openai.com."""
    called: list[str] = []

    async def _fake_chat(**kwargs):
        called.append("chat_completions")
        yield client.StreamChunk(
            type="response_complete", response=client.LLMResponse(content="from-chat")
        )

    async def _fake_responses(**kwargs):
        called.append("responses")
        yield client.StreamChunk(
            type="response_complete",
            response=client.LLMResponse(content="from-responses"),
        )

    monkeypatch.setattr(client, "OPENAI_AVAILABLE", True)
    monkeypatch.setattr(client, "OPENAI_API_KEY", "test-key")
    monkeypatch.setattr(client, "OPENAI_API_MODE", "auto")
    monkeypatch.setattr(client, "stream_openai_with_tools", _fake_chat)
    monkeypatch.setattr(client, "stream_openai_responses_with_tools", _fake_responses)

    # Standard OpenAI URL -> responses
    chunks_openai = [
        c
        async for c in client.stream_ai_response_with_tools(
            messages=[{"role": "user", "content": "hi"}],
            system_prompt="sys",
            tools=[],
            config=client.LLMConfig(
                provider="openai",
                model="gpt-6-sol",
                base_url="https://api.openai.com/v1",
            ),
        )
    ]
    assert chunks_openai[-1].response is not None
    assert chunks_openai[-1].response.content == "from-responses"

    # Third-party compatible endpoint -> chat_completions
    chunks_proxy = [
        c
        async for c in client.stream_ai_response_with_tools(
            messages=[{"role": "user", "content": "hi"}],
            system_prompt="sys",
            tools=[],
            config=client.LLMConfig(
                provider="openai",
                model="gemini-2.5-flash",
                base_url="https://generativelanguage.googleapis.com/v1beta/openai/",
            ),
        )
    ]
    assert chunks_proxy[-1].response is not None
    assert chunks_proxy[-1].response.content == "from-chat"
    assert called == ["responses", "chat_completions"]


@pytest.mark.parametrize("with_call", [False, True])
async def test_a_cut_off_answer_says_so(monkeypatch, with_call):
    """The model can use the whole limit for its reasoning and say nothing."""
    call = SimpleNamespace(
        type="response.output_item.done",
        item=SimpleNamespace(
            type="function_call", call_id="c", name="get_hint", arguments="{}"
        ),
    )
    end = SimpleNamespace(
        type="response.incomplete",
        response=SimpleNamespace(
            incomplete_details=SimpleNamespace(reason="max_output_tokens"),
            usage=SimpleNamespace(
                input_tokens=10, output_tokens=4096, input_tokens_details=None
            ),
        ),
    )

    class FakeOpenAI:
        def __init__(self, **kwargs):
            self.responses = SimpleNamespace(create=self.create)

        async def create(self, **kwargs):
            async def events():
                for event in [call, end] if with_call else [end]:
                    yield event

            return events()

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

    monkeypatch.setattr(client, "OPENAI_AVAILABLE", True)
    monkeypatch.setattr(client, "OPENAI_API_KEY", "test-openai-key")
    monkeypatch.setattr(client, "openai", SimpleNamespace(AsyncOpenAI=FakeOpenAI))
    chunks = [
        c
        async for c in client.stream_ai_response_with_tools(
            messages=[{"role": "user", "content": "Hi"}],
            system_prompt="Coach",
            tools=[],
            config=client.LLMConfig(
                provider="openai", model="m", openai_api_mode="responses"
            ),
        )
    ]
    response = chunks[-1].response
    assert response.stop_reason == "max_output_tokens"
    assert (response.output_tokens, response.has_tool_calls) == (4096, with_call)
