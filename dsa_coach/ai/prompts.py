"""The system prompt of the coach: a fixed core and a part that changes each turn.

The core is ``skills/core.md``. The other part has the active skills
(``skill_router``) and the data of the student (``student_context``).
"""

from __future__ import annotations

from typing import Any

from .skill_router import compose_active_skills, load_core_prompt

COACH_AGENT_SYSTEM_PROMPT = load_core_prompt()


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

        member_since = profile.get("member_since") or "N/A"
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
