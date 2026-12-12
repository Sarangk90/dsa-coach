"""System prompts and context builders (re-export facade).

Actual implementations live in:
- system_prompt.py: COACH_AGENT_SYSTEM_PROMPT (canonical prompt)
- student_context.py: build_student_context + format helpers
"""

from __future__ import annotations

from typing import Any

from .skill_router import compose_active_skills
from .student_context import (
    _compute_return_guidance,
    _compute_slice_progress,
    _compute_time_budget_line,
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
    "_compute_return_guidance",
    "_compute_slice_progress",
    "_compute_time_budget_line",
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
    dashboard_state: dict | None,
    student_context: str | None,
    active_skills: list[str] | None = None,
) -> str:
    """Build the per-turn dynamic suffix (active coaching skills + student data)."""
    parts: list[str] = []
    if active_skills:
        skills_text = compose_active_skills(active_skills)
        if skills_text:
            parts.append(skills_text)

    if student_context:
        parts.append(student_context)
    elif dashboard_state:
        profile = dashboard_state.get("profile", {})
        current = dashboard_state.get("current_quest")
        alerts = dashboard_state.get("alerts", [])

        member_since = profile.get("member_since") or profile.get("created_at") or "N/A"
        parts.append(
            f"""## CURRENT SESSION CONTEXT
- User: {profile.get("name", "Unknown")}
- Quests Completed: {profile.get("quests_completed", 0)}
- Member Since: {str(member_since)[:10]}
- Current Quest: {current["title"] if current else "None"}
- Alerts: {len(alerts)} items needing attention
"""
        )

    return "\n\n".join(parts)


def get_agent_system_prompt(
    dashboard_state: dict | None = None,
    student_context: str | None = None,
    active_skills: list[str] | None = None,
) -> str:
    """Flat-string form of the system prompt (used for OpenAI)."""
    dynamic = _build_dynamic_context_text(
        dashboard_state, student_context, active_skills=active_skills
    )
    if not dynamic:
        return COACH_AGENT_SYSTEM_PROMPT
    return f"{COACH_AGENT_SYSTEM_PROMPT}\n\n{dynamic}"


def get_agent_system_blocks(
    dashboard_state: dict | None = None,
    student_context: str | None = None,
    active_skills: list[str] | None = None,
) -> list[dict[str, Any]]:
    """System prompt as cache_control-tagged blocks for Anthropic.

    Block 1 holds the lean static Core Persona (cached across every turn).
    Block 2 holds the active situational skills + per-turn student context.
    """
    blocks: list[dict[str, Any]] = [
        {
            "type": "text",
            "text": COACH_AGENT_SYSTEM_PROMPT,
            "cache_control": {"type": "ephemeral"},
        }
    ]

    dynamic = _build_dynamic_context_text(
        dashboard_state, student_context, active_skills=active_skills
    )
    if dynamic:
        blocks.append(
            {
                "type": "text",
                "text": dynamic,
                "cache_control": {"type": "ephemeral"},
            }
        )

    return blocks
