"""System prompts and context builders (re-export facade).

Actual implementations live in:
- system_prompt.py: COACH_AGENT_SYSTEM_PROMPT (canonical prompt)
- student_context.py: build_student_context + format helpers
"""

from __future__ import annotations

from typing import Any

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
    build_student_context,
)
from .system_prompt import COACH_AGENT_SYSTEM_PROMPT

__all__ = [
    "COACH_AGENT_SYSTEM_PROMPT",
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
]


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

        member_since = profile.get("member_since") or profile.get("created_at") or "N/A"
        return f"""## CURRENT SESSION CONTEXT
- User: {profile.get("name", "Unknown")}
- Quests Completed: {profile.get("quests_completed", 0)}
- Member Since: {str(member_since)[:10]}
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
    """
    dynamic = _build_dynamic_context_text(dashboard_state, student_context)
    if not dynamic:
        return COACH_AGENT_SYSTEM_PROMPT
    return f"{COACH_AGENT_SYSTEM_PROMPT}\n\n{dynamic}"


def get_agent_system_blocks(
    dashboard_state: dict | None = None, student_context: str | None = None
) -> list[dict[str, Any]]:
    """
    Get the system prompt as cache_control-tagged content blocks for Anthropic.

    Splits the always-identical static prompt from the small per-turn dynamic
    student context into separate blocks, each with its own ephemeral cache
    breakpoint.
    """
    blocks: list[dict[str, Any]] = [
        {
            "type": "text",
            "text": COACH_AGENT_SYSTEM_PROMPT,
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
