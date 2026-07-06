"""System prompts and context builders (re-export facade).

Actual implementations live in:
- system_prompt.py: COACH_AGENT_SYSTEM_PROMPT (~740 lines), the default prompt
- system_prompt_v2.py: COACH_AGENT_SYSTEM_PROMPT_V2, a shrunk variant behind
  the COACH_PROMPT_V2 env toggle (see _active_system_prompt below)
- student_context.py: build_student_context + format helpers
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from .student_context import (
    _compute_slice_progress,
    _format_activity,
    _format_concepts,
    _format_current_session,
    _format_due_reviews,
    _format_mastery_snapshot,
    _format_mistakes,
    _format_slice_progress,
    _format_wins,
    _get_current_slice,
    _prompt_v2_enabled,
    build_student_context,
)
from .system_prompt import COACH_AGENT_SYSTEM_PROMPT
from .system_prompt_v2 import COACH_AGENT_SYSTEM_PROMPT_V2

if TYPE_CHECKING:
    pass

__all__ = [
    "COACH_AGENT_SYSTEM_PROMPT",
    "COACH_AGENT_SYSTEM_PROMPT_V2",
    "build_student_context",
    "get_agent_system_prompt",
    "get_agent_system_blocks",
    # Private helpers re-exported for test access
    "_compute_slice_progress",
    "_format_activity",
    "_format_concepts",
    "_format_current_session",
    "_format_due_reviews",
    "_format_mastery_snapshot",
    "_format_mistakes",
    "_format_slice_progress",
    "_format_wins",
    "_get_current_slice",
    "_prompt_v2_enabled",
]


def _active_system_prompt() -> str:
    """Select the static system prompt based on the COACH_PROMPT_V2 toggle.

    Read at call time (not import time) so the toggle can be flipped per
    process/test run without reloading modules. Defaults to the original v1
    prompt; set COACH_PROMPT_V2=1 to A/B the shrunk v2 variant.
    """
    return (
        COACH_AGENT_SYSTEM_PROMPT_V2
        if _prompt_v2_enabled()
        else COACH_AGENT_SYSTEM_PROMPT
    )


def _build_dynamic_context_text(
    dashboard_state: dict | None, student_context: str | None
) -> str:
    """Build the per-turn dynamic context suffix (student data), or "" if none.

    Shared by get_agent_system_prompt (flat string, used for the OpenAI path)
    and get_agent_system_blocks (cache_control-tagged blocks for Anthropic
    prompt caching) so the two representations can't drift apart.
    """
    # Prefer rich student context if available
    if student_context:
        return student_context

    # Fallback to dashboard_state if student_context is unavailable
    if dashboard_state:
        profile = dashboard_state.get("profile", {})
        current = dashboard_state.get("current_quest")
        alerts = dashboard_state.get("alerts", [])

        return f"""## CURRENT SESSION CONTEXT
- User: {profile.get("name", "Unknown")}
- Quests Completed: {profile.get("quests_completed", 0)}
- Member Since: {profile.get("created_at", "N/A")[:10]}
- Current Quest: {current["title"] if current else "None"}
- Alerts: {len(alerts)} items needing attention
"""

    return ""


def get_agent_system_prompt(
    dashboard_state: dict | None = None, student_context: str | None = None
) -> str:
    """
    Get the system prompt for the coaching agent with student context.

    Flat-string form of the system prompt. Used for the OpenAI path, which
    doesn't support prompt caching. The Anthropic path should prefer
    get_agent_system_blocks() so the large static prompt can be served from
    Anthropic's prompt cache.

    Args:
        dashboard_state: Dashboard state used as contextual fallback
        student_context: Comprehensive student context string from build_student_context()

    Returns:
        Complete system prompt with student context
    """
    dynamic = _build_dynamic_context_text(dashboard_state, student_context)
    active_prompt = _active_system_prompt()
    if not dynamic:
        return active_prompt
    return f"{active_prompt}\n\n{dynamic}"


def get_agent_system_blocks(
    dashboard_state: dict | None = None, student_context: str | None = None
) -> list[dict[str, Any]]:
    """
    Get the system prompt as cache_control-tagged content blocks for Anthropic.

    Splits the always-identical static prompt (13K+ tokens) from the small
    per-turn dynamic student context into separate blocks, each with its own
    ephemeral cache breakpoint. This lets the large static block keep hitting
    Anthropic's prompt cache even when the dynamic block changes between
    turns, instead of invalidating the whole prefix on every student-data
    update.

    Args:
        dashboard_state: Dashboard state used as contextual fallback
        student_context: Comprehensive student context string from build_student_context()

    Returns:
        List of 1-2 content blocks (static prompt, optional dynamic context),
        each carrying `cache_control: {"type": "ephemeral"}`.
    """
    blocks: list[dict[str, Any]] = [
        {
            "type": "text",
            "text": _active_system_prompt(),
            "cache_control": {"type": "ephemeral"},
        }
    ]

    dynamic = _build_dynamic_context_text(dashboard_state, student_context)
    if dynamic:
        blocks.append(
            {
                "type": "text",
                "text": dynamic,
                "cache_control": {"type": "ephemeral"},
            }
        )

    return blocks
