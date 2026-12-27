"""The Explained label is on only for a coach that passed the accuracy check."""

import pytest
import uvicorn

import coach
from dsa_coach.ai import client
from dsa_coach.api import app as api_app
from dsa_coach.domain import credit


@pytest.fixture
def setup(monkeypatch):
    """Set the provider settings as ``.env`` does, and restore the label."""
    monkeypatch.setattr(credit, "EXPLAINED_RELEASED", False)

    def apply(provider, *, openai_key="k", anthropic_key="k", model="gpt-6-sol"):
        monkeypatch.setattr(client, "PREFERRED_PROVIDER", provider)
        monkeypatch.setattr(client, "OPENAI_AVAILABLE", True)
        monkeypatch.setattr(client, "ANTHROPIC_AVAILABLE", True)
        monkeypatch.setattr(client, "OPENAI_API_KEY", openai_key)
        monkeypatch.setattr(client, "ANTHROPIC_API_KEY", anthropic_key)
        monkeypatch.setattr(client, "OPENAI_MODEL", model)
        monkeypatch.setattr(client, "ANTHROPIC_MODEL", "claude-sonnet-5")

    return apply


CASES = [
    ("openai", {}, "gpt-6-sol", True),
    ("openai", {"model": "gpt-6.2-sol"}, "gpt-6.2-sol", False),
    ("anthropic", {}, "claude-sonnet-5", False),
    # Without its key, the preferred provider is not the one that answers.
    ("anthropic", {"anthropic_key": None}, "gpt-6-sol", True),
    ("openai", {"openai_key": None}, None, False),
    ("anthropic", {"openai_key": None, "anthropic_key": None}, None, False),
]


@pytest.mark.parametrize(("provider", "keys", "model", "checked"), CASES)
def test_the_app_starts_with_the_label_only_for_a_checked_coach(
    setup, monkeypatch, capsys, provider, keys, model, checked
):
    setup(provider, **keys)
    seen = []
    monkeypatch.setattr(api_app, "create_app", lambda **_: None)
    monkeypatch.setattr(
        uvicorn, "run", lambda *a, **k: seen.append(credit.EXPLAINED_RELEASED)
    )
    coach.cmd_web(open_browser=False)
    assert client.active_model() == model
    assert seen == [checked]
    assert ("Explained label is off" in capsys.readouterr().out) is not checked


@pytest.mark.parametrize(("provider", "keys", "model", "_checked"), CASES)
async def test_the_named_model_is_the_one_that_answers(
    setup, monkeypatch, provider, keys, model, _checked
):
    setup(provider, **keys)
    answered = []

    def fake(name):
        async def stream(**_):
            answered.append(name())
            yield client.StreamChunk(type="text_delta", text="hi")

        return stream

    for function, name in {
        "stream_anthropic_with_tools": lambda: client.ANTHROPIC_MODEL,
        "stream_openai_with_tools": lambda: client.OPENAI_MODEL,
        "stream_openai_responses_with_tools": lambda: client.OPENAI_MODEL,
    }.items():
        monkeypatch.setattr(client, function, fake(name))

    async def ask():
        async for _ in client.stream_ai_response_with_tools([], "", []):
            pass

    if model is None:
        with pytest.raises(RuntimeError, match="No LLM provider"):
            await ask()
    else:
        await ask()
        assert answered == [model]
