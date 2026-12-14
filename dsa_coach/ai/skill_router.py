"""Modular coaching skill loader and deterministic router.

Replaces the monolithic 575-line system prompt with:
- A lean, always-cached Core Persona (`skills/core.md`)
- Composable situational skills (`skills/*.md`) selected per turn based on
  session mode, Blind Mode, time budget (e.g. 15-minute sprint), and student
  friction signals (struggling concepts / recurring mistakes).
"""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

from ..agent.workflows import SessionMode

SKILLS_DIR = Path(__file__).parent / "skills"

ALL_SKILL_NAMES: tuple[str, ...] = (
    "learn_pattern",
    "relearning",
    "guided_practice",
    "blind_review",
    "sprint_15m",
    "mock_interview",
    "code_review",
    "stuck_recovery",
)


@lru_cache(maxsize=1)
def load_core_prompt() -> str:
    """Load the lean, always-cached Core Persona prompt."""
    return (SKILLS_DIR / "core.md").read_text(encoding="utf-8").strip()


@lru_cache(maxsize=16)
def load_skill(name: str) -> str:
    """Load a named coaching skill markdown module."""
    if name not in ALL_SKILL_NAMES:
        raise ValueError(f"Unknown coaching skill: {name!r}")
    return (SKILLS_DIR / f"{name}.md").read_text(encoding="utf-8").strip()


# Require pacing/session phrasing around short/quick/fast/brief so DSA terms
# like "fast and slow pointers", "quick select", or "short circuit" stay normal.
_QUICK_REQUEST = re.compile(
    r"\b(?:"
    r"(?:quick|fast|short|brief)\s+"
    r"(?:review|session|recap|refresher|drill|check|practice|warmup|warm-up|summary|pass|round|sprint)"
    r"|keep\s+it\s+(?:quick|short|brief|fast)"
    r"|in\s+a\s+(?:hurry|rush)"
    r"|sprint|before standup|between meetings"
    r"|(?:5|10|15)[ -]?(?:m|min(?:ute)?s?)"
    r")\b"
)
# Require an affirmative request. Mentioning an interview in a question,
# quote or refusal must not switch the coach into interviewer mode.
_MOCK_REQUEST = re.compile(
    r"^(?:please[ ,]+)?(?:(?:can|could|would) you |let['’]s |i (?:want|need) )?"
    r"(?:(?:start|do|run|try) )?(?:a )?(?:blind )?"
    r"(?:mock interview(?: me)?|mock me|simulate (?:an )?interview|45[ -]?m(?:in)? mock)"
    r"(?: (?:right )?now)?(?:,? please)?[.!?]*$"
)


def select_skills(
    *,
    mode: SessionMode = SessionMode.GREETING,
    blind_mode: bool = False,
    time_budget_mins: int | None = None,
    has_friction: bool = False,
    user_message: str = "",
    relearning: bool = False,
) -> list[str]:
    """Deterministically select the minimal set of active coaching skills for a turn."""
    selected: list[str] = []
    low_msg = (user_message or "").lower()
    wants_mock = bool(_MOCK_REQUEST.match(low_msg.strip()))
    wants_quick = bool(_QUICK_REQUEST.search(low_msg))

    if mode == SessionMode.SIMULATING:
        return ["mock_interview"]
    if relearning and not blind_mode:
        feedback = any(
            request in low_msg
            for request in (
                "review my",
                "check my code",
                "debug my",
                "feedback on",
                "why does my",
                "what's wrong with",
            )
        )
        return ["relearning", "code_review"] if feedback else ["relearning"]
    if mode == SessionMode.LEARNING:
        selected.append("learn_pattern")
    elif mode == SessionMode.PRACTICING:
        selected.extend(["guided_practice", "code_review"])
    elif mode == SessionMode.REVIEWING:
        if blind_mode:
            selected.append("blind_review")
        else:
            selected.append("guided_practice")
        if (time_budget_mins is None or time_budget_mins > 20) and not wants_quick:
            selected.append("code_review")
    elif wants_mock:
        selected.extend(["mock_interview", "code_review"])
    else:
        selected.append("guided_practice")

    if (time_budget_mins is not None and time_budget_mins <= 20) or wants_quick:
        selected.append("sprint_15m")

    # Never inject recovery coddling into a strict mock interview.
    if has_friction and not wants_mock:
        selected.append("stuck_recovery")

    # Deduplicate while preserving order.
    deduped: list[str] = []
    for name in selected:
        if name not in deduped:
            deduped.append(name)
    return deduped


def compose_active_skills(skill_names: list[str]) -> str:
    """Render selected skills into a compact tagged block for Block 2 injection."""
    if not skill_names:
        return ""
    sections = [
        f'<skill name="{name}">\n{load_skill(name)}\n</skill>' for name in skill_names
    ]
    return "<active_skills>\n" + "\n\n".join(sections) + "\n</active_skills>"
