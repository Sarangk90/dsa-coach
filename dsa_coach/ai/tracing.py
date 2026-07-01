"""Optional Langfuse tracing for LLM calls.

Wraps Anthropic/OpenAI calls as Langfuse "generation" observations so prompts,
responses, token usage, and cost are inspectable in the Langfuse UI. Fully
optional: gracefully disabled (no-ops) when the `langfuse` package isn't
installed or `LANGFUSE_PUBLIC_KEY`/`LANGFUSE_SECRET_KEY` aren't set, mirroring
the fallback pattern used by the Obsidian MCP integration
(see `dsa_coach/mcp/client.py`).
"""

from __future__ import annotations

import os
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from ..logging_config import get_logger

logger = get_logger("ai.tracing")

LANGFUSE_AVAILABLE = False
_LANGFUSE_IMPORT_ERROR: str | None = None
try:
    from langfuse import get_client, propagate_attributes

    LANGFUSE_AVAILABLE = True
except ImportError as e:
    _LANGFUSE_IMPORT_ERROR = str(e)

_warned_misconfigured = False


def tracing_enabled() -> bool:
    """Check if Langfuse tracing is installed and configured via env vars.

    If credentials are set but the SDK is missing/incompatible (e.g. an old
    `langfuse<3` install shadowing the one this project depends on - see
    `pyproject.toml`), warns once via the `dsa_coach.ai.tracing` logger
    (`logs/coach.log`) instead of silently staying disabled, since that
    combination almost always means the wrong Python interpreter/venv is
    active rather than an intentional opt-out.
    """
    global _warned_misconfigured

    has_credentials = bool(os.getenv("LANGFUSE_PUBLIC_KEY")) and bool(
        os.getenv("LANGFUSE_SECRET_KEY")
    )
    if has_credentials and not LANGFUSE_AVAILABLE and not _warned_misconfigured:
        _warned_misconfigured = True
        logger.warning(
            "LANGFUSE_PUBLIC_KEY/LANGFUSE_SECRET_KEY are set but tracing is "
            "disabled: %s. This usually means `python` is resolving to a "
            "different interpreter than the project's uv-managed .venv "
            "(check `which python` vs `.venv/bin/python`). Fix: run via "
            "`uv run python coach.py` or `source .venv/bin/activate` first.",
            _LANGFUSE_IMPORT_ERROR,
        )

    return LANGFUSE_AVAILABLE and has_credentials


class _NoOpObservation:
    """Stand-in for a Langfuse observation when tracing is disabled.

    Lets call sites unconditionally call `.update(...)` without branching
    on whether tracing is configured.
    """

    def update(self, **_kwargs: Any) -> _NoOpObservation:
        return self


@contextmanager
def traced_generation(
    *,
    name: str,
    provider: str,
    model: str,
    input_data: Any,
    metadata: dict[str, Any] | None = None,
) -> Iterator[Any]:
    """Wrap a single LLM API call as a Langfuse "generation" observation.

    Yields an object exposing `.update(output=..., usage_details=...)`,
    called after the API response is available. No-ops when tracing isn't
    configured.
    """
    if not tracing_enabled():
        yield _NoOpObservation()
        return

    langfuse = get_client()
    with langfuse.start_as_current_observation(
        as_type="generation",
        name=name,
        model=model,
        input=input_data,
        metadata={"provider": provider, **(metadata or {})},
    ) as generation:
        yield generation


@contextmanager
def traced_turn(
    *,
    name: str,
    user_id: str,
    session_id: str | None = None,
    tags: list[str] | None = None,
) -> Iterator[Any]:
    """Wrap a full agent turn (user message -> final reply) as a root trace.

    Groups every LLM generation made while handling one user message under a
    single trace and propagates `user_id`/`session_id` to them, so
    conversations are browsable in Langfuse's Sessions view.
    """
    if not tracing_enabled():
        yield _NoOpObservation()
        return

    langfuse = get_client()
    with langfuse.start_as_current_observation(as_type="span", name=name) as span:
        propagate_kwargs: dict[str, Any] = {"user_id": user_id, "tags": tags or []}
        if session_id:
            propagate_kwargs["session_id"] = session_id
        with propagate_attributes(**propagate_kwargs):
            yield span


def flush() -> None:
    """Flush buffered Langfuse events. Call before short-lived processes exit."""
    if tracing_enabled():
        get_client().flush()
