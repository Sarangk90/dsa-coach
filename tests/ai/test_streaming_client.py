"""TDD tests for async streaming LLM client (Anthropic + OpenAI) and LLMConfig."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from dsa_coach.ai import client


class _FakeAnthropicStream:
    """Async context manager + async iterator mimicking anthropic.messages.stream."""

    def __init__(self, events: list, final_message):
        self._events = events
        self._final_message = final_message

    async def __aenter__(self):
        return self

    async def __aexit__(self, _exc_type, _exc, _tb):
        return False

    def __aiter__(self):
        async def _gen():
            for ev in self._events:
                yield ev

        return _gen()

    async def get_final_message(self):
        return self._final_message


@pytest.mark.parametrize("workspace_id", [None, "workspace-test"])
@pytest.mark.asyncio
async def test_anthropic_workspace_header_on_all_request_paths(
    monkeypatch, workspace_id
):
    if workspace_id is None:
        monkeypatch.delenv("ANTHROPIC_WORKSPACE_ID", raising=False)
    else:
        monkeypatch.setenv("ANTHROPIC_WORKSPACE_ID", workspace_id)
    monkeypatch.setattr(client, "ANTHROPIC_AVAILABLE", True)
    monkeypatch.setattr(client, "ANTHROPIC_API_KEY", "test-key")
    monkeypatch.setattr(client, "PREFERRED_PROVIDER", "anthropic")

    constructors = []
    response = SimpleNamespace(
        content=[SimpleNamespace(type="text", text="hello")],
        stop_reason="end_turn",
        usage=SimpleNamespace(input_tokens=1, output_tokens=1),
    )

    class SyncClient:
        def __init__(self, **kwargs):
            constructors.append(kwargs)
            self.messages = SimpleNamespace(create=lambda **_: response)

    class AsyncClient:
        def __init__(self, **kwargs):
            constructors.append(kwargs)
            self.messages = SimpleNamespace(
                create=self.create,
                stream=lambda **_: _FakeAnthropicStream([], response),
            )

        async def create(self, **kwargs):
            return response

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

    monkeypatch.setattr(
        client,
        "anthropic",
        SimpleNamespace(Anthropic=SyncClient, AsyncAnthropic=AsyncClient),
    )
    messages = [{"role": "user", "content": "hi"}]
    client.call_anthropic(messages, "system")
    client.get_ai_response_with_usage("hi", "system")
    await client.call_anthropic_with_tools(messages, "system", [])
    _ = [
        chunk
        async for chunk in client.stream_anthropic_with_tools(messages, "system", [])
    ]

    expected = {"anthropic-workspace-id": workspace_id} if workspace_id else None
    assert len(constructors) == 4
    assert all(kwargs.get("default_headers") == expected for kwargs in constructors)


@pytest.mark.asyncio
async def test_stream_anthropic_with_tools_yields_deltas_and_preserves_signature(
    monkeypatch,
):
    """Streaming Anthropic emits thinking & text deltas and finalizes with signature + tool calls."""
    captured_kwargs = {}

    events = [
        SimpleNamespace(
            type="content_block_delta",
            delta=SimpleNamespace(type="thinking_delta", thinking="Let me check "),
        ),
        SimpleNamespace(
            type="content_block_delta",
            delta=SimpleNamespace(type="thinking_delta", thinking="the invariant."),
        ),
        SimpleNamespace(
            type="content_block_delta",
            delta=SimpleNamespace(type="text_delta", text="Good intuition. "),
        ),
        SimpleNamespace(
            type="content_block_delta",
            delta=SimpleNamespace(type="text_delta", text="What moves left?"),
        ),
    ]
    final_msg = SimpleNamespace(
        content=[
            SimpleNamespace(
                type="thinking",
                thinking="Let me check the invariant.",
                signature="sig-abc-123",
            ),
            SimpleNamespace(type="text", text="Good intuition. What moves left?"),
            SimpleNamespace(
                type="tool_use",
                id="tu_1",
                name="get_dashboard",
                input={"include_matrix": False},
            ),
        ],
        stop_reason="tool_use",
        usage=SimpleNamespace(
            input_tokens=120,
            output_tokens=45,
            cache_read_input_tokens=80,
            cache_creation_input_tokens=10,
        ),
    )

    class _FakeAsyncAnthropic:
        def __init__(self, **kwargs):
            self.messages = SimpleNamespace(stream=self._stream)

        def _stream(self, **kwargs):
            captured_kwargs.update(kwargs)
            return _FakeAnthropicStream(events, final_msg)

        async def __aenter__(self):
            return self

        async def __aexit__(self, _exc_type, _exc, _tb):
            return False

    monkeypatch.setattr(client, "ANTHROPIC_AVAILABLE", True)
    monkeypatch.setattr(client, "ANTHROPIC_API_KEY", "test-key")
    monkeypatch.setattr(
        client, "anthropic", SimpleNamespace(AsyncAnthropic=_FakeAsyncAnthropic)
    )

    chunks = [
        chunk
        async for chunk in client.stream_anthropic_with_tools(
            messages=[{"role": "user", "content": "Help me with sliding window"}],
            system="You are a Socratic coach.",
            tools=[{"name": "get_dashboard", "description": "d", "input_schema": {}}],
            enable_thinking=True,
        )
    ]

    thinking_deltas = [c.text for c in chunks if c.type == "thinking_delta"]
    text_deltas = [c.text for c in chunks if c.type == "text_delta"]
    completes = [c for c in chunks if c.type == "response_complete"]

    assert "".join(thinking_deltas) == "Let me check the invariant."
    assert "".join(text_deltas) == "Good intuition. What moves left?"
    assert len(completes) == 1

    resp = completes[0].response
    assert resp is not None
    assert resp.thinking == "Let me check the invariant."
    assert resp.thinking_signature == "sig-abc-123"
    assert resp.content == "Good intuition. What moves left?"
    assert len(resp.tool_calls) == 1
    assert resp.tool_calls[0].id == "tu_1"
    assert resp.tool_calls[0].arguments == {"include_matrix": False}
    assert resp.cache_read_tokens == 80
    assert captured_kwargs["thinking"] == {"type": "adaptive"}


@pytest.mark.asyncio
async def test_stream_openai_with_tools_assembles_fragmented_tool_calls_and_usage(
    monkeypatch,
):
    """Streaming OpenAI reassembles fragmented tool_calls by index and preserves usage."""
    captured_kwargs = {}

    stream_events = [
        SimpleNamespace(
            choices=[
                SimpleNamespace(
                    delta=SimpleNamespace(content="Checking ", tool_calls=None),
                    finish_reason=None,
                )
            ],
            usage=None,
        ),
        SimpleNamespace(
            choices=[
                SimpleNamespace(
                    delta=SimpleNamespace(
                        content=None,
                        tool_calls=[
                            SimpleNamespace(
                                index=0,
                                id="call_0",
                                function=SimpleNamespace(
                                    name="start_quest", arguments='{"quest'
                                ),
                            )
                        ],
                    ),
                    finish_reason=None,
                )
            ],
            usage=None,
        ),
        SimpleNamespace(
            choices=[
                SimpleNamespace(
                    delta=SimpleNamespace(
                        content=None,
                        tool_calls=[
                            SimpleNamespace(
                                index=0,
                                id=None,
                                function=SimpleNamespace(
                                    name="", arguments='_id": "q1"}'
                                ),
                            )
                        ],
                    ),
                    finish_reason="tool_calls",
                )
            ],
            usage=None,
        ),
        SimpleNamespace(
            choices=[],
            usage=SimpleNamespace(prompt_tokens=90, completion_tokens=22),
        ),
    ]

    async def _aiter_events():
        for ev in stream_events:
            yield ev

    class _FakeAsyncOpenAI:
        def __init__(self, **kwargs):
            self.chat = SimpleNamespace(
                completions=SimpleNamespace(create=self._create)
            )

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

    chunks = [
        chunk
        async for chunk in client.stream_openai_with_tools(
            messages=[{"role": "user", "content": "Start quest"}],
            tools=[{"type": "function", "function": {"name": "start_quest"}}],
        )
    ]

    assert [c.text for c in chunks if c.type == "text_delta"] == ["Checking "]
    final = [c for c in chunks if c.type == "response_complete"][0].response
    assert final is not None
    assert final.content == "Checking "
    assert len(final.tool_calls) == 1
    assert final.tool_calls[0].id == "call_0"
    assert final.tool_calls[0].name == "start_quest"
    assert final.tool_calls[0].arguments == {"quest_id": "q1"}
    assert final.input_tokens == 90
    assert final.output_tokens == 22
    assert captured_kwargs["stream"] is True
    assert captured_kwargs["stream_options"] == {"include_usage": True}
    assert captured_kwargs["reasoning_effort"] == "none"
