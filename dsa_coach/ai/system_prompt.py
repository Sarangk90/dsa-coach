"""Canonical core system prompt for the DSA coaching agent.

Detailed situational protocols live as modular skills in ``dsa_coach/ai/skills/``
and are dynamically composed per turn by ``dsa_coach.ai.skill_router``.
"""

from __future__ import annotations

from .skill_router import load_core_prompt

COACH_AGENT_SYSTEM_PROMPT = load_core_prompt()
