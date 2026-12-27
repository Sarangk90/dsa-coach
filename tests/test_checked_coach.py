"""The Explained label is on only for a coach that passed the accuracy check."""

import httpx
import pytest
import uvicorn

import coach
from dsa_coach.agent.sdk_agent import SDKCoachAgent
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
    ("openai", {"openai_key": None}, "claude-sonnet-5", False),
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


@pytest.mark.parametrize(("provider", "keys", "model", "_checked"), CASES)
async def test_every_part_of_the_app_uses_the_same_provider(
    setup, monkeypatch, tmp_path, provider, keys, model, _checked
):
    """The status, the chat and the calls outside the chat never disagree."""
    setup(provider, **keys)
    name = {"claude-sonnet-5": "anthropic", None: None}.get(model, "openai")
    answered = []

    async def with_tools(who):
        answered.append(who)
        return client.LLMResponse(content="hi")

    for who in ("anthropic", "openai"):
        monkeypatch.setattr(
            client, f"call_{who}", lambda *a, who=who, **k: answered.append(who) or ""
        )
        monkeypatch.setattr(
            client, f"call_{who}_with_tools", lambda *a, who=who, **k: with_tools(who)
        )

    assert client.active_provider() == name
    assert client.check_ai_available()[0] is (name is not None)
    if name is None:
        with pytest.raises(RuntimeError, match="No LLM provider"):
            client.get_ai_response("hi", "")
        with pytest.raises(RuntimeError, match="No LLM provider"):
            await client.get_ai_response_with_tools([], "", [])
    else:
        client.get_ai_response("hi", "")
        await client.get_ai_response_with_tools([], "", [])
        assert answered == [name, name]

    app = api_app.create_app(
        db_path=tmp_path / "api.db",
        solutions_dir=tmp_path / "solutions",
        allow_test_host=True,
    )
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1:8000"
        ) as c:
            for path in ("bootstrap", "dashboard"):
                ai = (await c.get(f"/api/{path}")).json()["ai"]
                assert (ai["available"], ai["provider"]) == (name is not None, name)
        agent = SDKCoachAgent(app.state.coach.db)
        await agent.initialize()
        limit = 200_000 if name == "anthropic" else 128_000
        assert agent._token_usage.context_limit == limit


@pytest.mark.parametrize("provider", ["openai", "anthropic"])
def test_a_named_model_stays_with_its_provider(setup, provider):
    """A call that names a model must not send that name to the other provider."""
    setup(provider, **{f"{provider}_key": None})
    config = client.LLMConfig(provider=provider, model="some-model")
    assert client.active_provider(config) is None


@pytest.mark.parametrize(
    ("provider", "other"), [("openai", "anthropic"), ("anthropic", "openai")]
)
def test_a_key_in_a_call_never_goes_to_the_other_provider(
    setup, monkeypatch, provider, other
):
    setup(provider, openai_key=None, anthropic_key=None)
    config = client.LLMConfig(provider=provider, api_key="key-of-this-provider")
    assert client.active_provider(config) == provider
    monkeypatch.setattr(client, f"{provider.upper()}_AVAILABLE", False)
    assert client.active_provider(config) is None
    monkeypatch.setattr(client, f"{other.upper()}_API_KEY", "k")
    assert client.active_provider(config) is None


def test_relearning_effort_follows_the_provider_that_answers(setup):
    setup("anthropic", anthropic_key=None)
    assert client.teaching_config(None).openai_reasoning_effort == "low"
