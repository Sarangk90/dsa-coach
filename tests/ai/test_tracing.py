"""Unit tests for optional Langfuse tracing wiring.

These tests never talk to the real Langfuse API: `tracing_enabled()` is
either exercised in its disabled state (no creds, the default via the
`_disable_langfuse_tracing` autouse fixture) or with a fake `get_client`
patched in.
"""

from __future__ import annotations

import pytest

from dsa_coach.ai import tracing


@pytest.fixture(autouse=True)
def _reset_warned_misconfigured():
    """Reset the one-time warning flag so each test observes fresh behavior."""
    tracing._warned_misconfigured = False
    yield
    tracing._warned_misconfigured = False


def test_tracing_disabled_without_credentials(monkeypatch):
    monkeypatch.delenv("LANGFUSE_PUBLIC_KEY", raising=False)
    monkeypatch.delenv("LANGFUSE_SECRET_KEY", raising=False)

    assert tracing.tracing_enabled() is False


def test_tracing_disabled_when_package_unavailable(monkeypatch):
    monkeypatch.setattr(tracing, "LANGFUSE_AVAILABLE", False)
    monkeypatch.setenv("LANGFUSE_PUBLIC_KEY", "pk-lf-test")
    monkeypatch.setenv("LANGFUSE_SECRET_KEY", "sk-lf-test")

    assert tracing.tracing_enabled() is False


def test_tracing_warns_once_when_credentials_set_but_sdk_unavailable(
    monkeypatch, caplog
):
    """Credentials-present-but-SDK-broken is almost always the wrong Python
    interpreter (see dsa_coach/ai/tracing.py docstring) - this must be loud,
    not silent, and only logged once even across repeated calls per turn.
    """
    monkeypatch.setattr(tracing, "LANGFUSE_AVAILABLE", False)
    monkeypatch.setattr(
        tracing, "_LANGFUSE_IMPORT_ERROR", "cannot import name 'get_client'"
    )
    monkeypatch.setenv("LANGFUSE_PUBLIC_KEY", "pk-lf-test")
    monkeypatch.setenv("LANGFUSE_SECRET_KEY", "sk-lf-test")

    with caplog.at_level("WARNING", logger="dsa_coach.ai.tracing"):
        tracing.tracing_enabled()
        tracing.tracing_enabled()  # Called again - should not warn twice

    warnings = [r for r in caplog.records if r.levelname == "WARNING"]
    assert len(warnings) == 1
    assert "wrong Python interpreter" not in warnings[0].message  # sanity: no typo
    assert "uv-managed .venv" in warnings[0].message


def test_tracing_does_not_warn_when_credentials_absent_and_sdk_unavailable(
    monkeypatch, caplog
):
    """No credentials + no SDK is a normal, intentional opt-out - stay silent."""
    monkeypatch.setattr(tracing, "LANGFUSE_AVAILABLE", False)
    monkeypatch.delenv("LANGFUSE_PUBLIC_KEY", raising=False)
    monkeypatch.delenv("LANGFUSE_SECRET_KEY", raising=False)

    with caplog.at_level("WARNING", logger="dsa_coach.ai.tracing"):
        tracing.tracing_enabled()

    assert len(caplog.records) == 0


def test_tracing_enabled_with_package_and_credentials(monkeypatch):
    monkeypatch.setattr(tracing, "LANGFUSE_AVAILABLE", True)
    monkeypatch.setenv("LANGFUSE_PUBLIC_KEY", "pk-lf-test")
    monkeypatch.setenv("LANGFUSE_SECRET_KEY", "sk-lf-test")

    assert tracing.tracing_enabled() is True


def test_traced_generation_noop_when_disabled(monkeypatch):
    monkeypatch.delenv("LANGFUSE_PUBLIC_KEY", raising=False)
    monkeypatch.delenv("LANGFUSE_SECRET_KEY", raising=False)

    with tracing.traced_generation(
        name="test-gen", provider="anthropic", model="claude", input_data={}
    ) as generation:
        # Must be safely callable without raising or hitting a real client.
        generation.update(output="anything", usage_details={"input": 1})


def test_traced_turn_noop_when_disabled(monkeypatch):
    monkeypatch.delenv("LANGFUSE_PUBLIC_KEY", raising=False)
    monkeypatch.delenv("LANGFUSE_SECRET_KEY", raising=False)

    with tracing.traced_turn(name="coach-turn", user_id="default", session_id="s1"):
        pass  # No exception means the no-op path worked.


def test_flush_noop_when_disabled(monkeypatch):
    monkeypatch.delenv("LANGFUSE_PUBLIC_KEY", raising=False)
    monkeypatch.delenv("LANGFUSE_SECRET_KEY", raising=False)

    tracing.flush()  # Must not raise even though no client is configured.


def test_traced_generation_uses_langfuse_client_when_enabled(monkeypatch):
    monkeypatch.setattr(tracing, "LANGFUSE_AVAILABLE", True)
    monkeypatch.setenv("LANGFUSE_PUBLIC_KEY", "pk-lf-test")
    monkeypatch.setenv("LANGFUSE_SECRET_KEY", "sk-lf-test")

    calls = {}

    class FakeGeneration:
        def __enter__(self):
            return self

        def __exit__(self, *exc_info):
            return False

        def update(self, **kwargs):
            calls["update"] = kwargs

    class FakeLangfuse:
        def start_as_current_observation(self, **kwargs):
            calls["start_as_current_observation"] = kwargs
            return FakeGeneration()

    monkeypatch.setattr(tracing, "get_client", lambda: FakeLangfuse())

    with tracing.traced_generation(
        name="anthropic-chat",
        provider="anthropic",
        model="claude-sonnet-5",
        input_data={"messages": []},
        metadata={"thinking_enabled": True},
    ) as generation:
        generation.update(output="hi", usage_details={"input": 1, "output": 2})

    assert calls["start_as_current_observation"]["as_type"] == "generation"
    assert calls["start_as_current_observation"]["name"] == "anthropic-chat"
    assert calls["start_as_current_observation"]["model"] == "claude-sonnet-5"
    assert calls["start_as_current_observation"]["metadata"]["provider"] == "anthropic"
    assert calls["start_as_current_observation"]["metadata"]["thinking_enabled"] is True
    assert calls["update"]["output"] == "hi"


def test_traced_turn_propagates_session_and_user(monkeypatch):
    monkeypatch.setattr(tracing, "LANGFUSE_AVAILABLE", True)
    monkeypatch.setenv("LANGFUSE_PUBLIC_KEY", "pk-lf-test")
    monkeypatch.setenv("LANGFUSE_SECRET_KEY", "sk-lf-test")

    calls = {}

    class FakeSpan:
        def __enter__(self):
            return self

        def __exit__(self, *exc_info):
            return False

    class FakeLangfuse:
        def start_as_current_observation(self, **kwargs):
            calls["start_as_current_observation"] = kwargs
            return FakeSpan()

    class FakePropagate:
        def __init__(self, **kwargs):
            calls["propagate_attributes"] = kwargs

        def __enter__(self):
            return self

        def __exit__(self, *exc_info):
            return False

    monkeypatch.setattr(tracing, "get_client", lambda: FakeLangfuse())
    monkeypatch.setattr(tracing, "propagate_attributes", FakePropagate)

    with tracing.traced_turn(
        name="coach-turn",
        user_id="default",
        session_id="session-1",
        tags=["practicing"],
    ):
        pass

    assert calls["start_as_current_observation"]["as_type"] == "span"
    assert calls["propagate_attributes"] == {
        "user_id": "default",
        "tags": ["practicing"],
        "session_id": "session-1",
    }


def test_traced_turn_omits_session_id_when_none(monkeypatch):
    monkeypatch.setattr(tracing, "LANGFUSE_AVAILABLE", True)
    monkeypatch.setenv("LANGFUSE_PUBLIC_KEY", "pk-lf-test")
    monkeypatch.setenv("LANGFUSE_SECRET_KEY", "sk-lf-test")

    calls = {}

    class FakeSpan:
        def __enter__(self):
            return self

        def __exit__(self, *exc_info):
            return False

    class FakeLangfuse:
        def start_as_current_observation(self, **kwargs):
            return FakeSpan()

    class FakePropagate:
        def __init__(self, **kwargs):
            calls["propagate_attributes"] = kwargs

        def __enter__(self):
            return self

        def __exit__(self, *exc_info):
            return False

    monkeypatch.setattr(tracing, "get_client", lambda: FakeLangfuse())
    monkeypatch.setattr(tracing, "propagate_attributes", FakePropagate)

    with tracing.traced_turn(name="coach-turn", user_id="default", session_id=None):
        pass

    assert "session_id" not in calls["propagate_attributes"]
