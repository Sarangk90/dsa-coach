"""Session & Quest tools (4): get_dashboard, start_quest, complete_quest, get_hint."""

from __future__ import annotations

import contextlib
import os
import webbrowser
from pathlib import Path

from ..constants import NOTE_SUGGESTION_THRESHOLD
from ..curriculum import get_pattern_name
from ..logging_config import ToolLogger
from ..services.attempts import finish_attempt, session_attempt
from ..services.dashboard_service import get_pattern_standings
from ..solution import ensure_quest_solution_file
from ..storage.db import Database
from .evidence import finish_message
from .quest_helpers import (
    SELECTABLE_CURRICULUM_MODES,
    _find_quest,
    _find_similar_quests,
    _get_active_mode,
    _get_all_quests_for_pattern,
    _get_solutions_dir,
    _normalize_pattern_id,
    _normalize_quest_id,
    _recommend_next_quest,
    _resolve_session,
    _set_active_mode,
    should_create_note,
)
from .registry import ToolResult, tool


def _is_headless() -> bool:
    """Return True when COACH_HEADLESS is enabled (e.g. web/API backend)."""
    return os.getenv("COACH_HEADLESS", "").strip().lower() in {"1", "true", "yes", "on"}


async def _pattern_score(
    db: Database, user_id: str, pattern_id: str, session_id: str
) -> int:
    """Return the 0-100 score of a pattern in the active curriculum."""
    mode = await _get_active_mode(db, user_id, session_id=session_id)
    standing = (await get_pattern_standings(db, user_id, mode)).get(pattern_id)
    return standing.score if standing else 0


@tool(
    name="get_dashboard",
    description="Get comprehensive session state including profile, current quest, weak patterns, and due reviews. Use at session start.",
    category="consolidated",
)
async def get_dashboard(
    db: Database,
    user_id: str = "default",
    session_id: str | None = None,
    blind_mode: bool = False,
) -> ToolResult:
    """
    Comprehensive dashboard for session start.

    Returns:
        - profile: User profile with stats
        - current_quest: Currently assigned quest (if any)
        - weak_patterns: Top 5 patterns needing work
        - due_reviews_count: Number of quests due for spaced repetition
        - alerts: Important notifications (reviews due, etc.)
    """
    # Get profile
    profile = await getattr(db, "get_profile_or_default", db.get_or_create_profile)(
        user_id
    )

    # Get session state
    session = await _resolve_session(db, user_id, session_id)
    effective_blind = blind_mode or bool(
        session and (session.metadata or {}).get("blind_mode", False)
    )
    current_quest = None
    if session and session.current_quest:
        quest = _find_quest(session.current_quest)
        if quest:
            current_quest = {
                "id": session.current_quest,
                "title": quest.get("title", session.current_quest),
                "pattern_id": None
                if effective_blind
                else quest.get("pattern", "unknown"),
                "pattern_name": None
                if effective_blind
                else quest.get("pattern_name", "Unknown"),
                "difficulty": quest.get("difficulty", "medium"),
            }

    # Get weak patterns (sorted by progress, lowest first)
    active_mode = await _get_active_mode(db, user_id, session_id=session_id)
    standings = await get_pattern_standings(db, user_id, active_mode)
    started = [s for s in standings.values() if s.score > 0]
    weak_patterns = (
        [] if effective_blind else sorted(started, key=lambda s: s.score)[:5]
    )

    # Get due reviews
    due_reviews = await db.get_due_reviews(user_id)

    # Build alerts
    alerts = []
    if due_reviews:
        alerts.append(
            {
                "type": "review",
                "message": f"{len(due_reviews)} quests due for review",
                "priority": "high" if len(due_reviews) >= 3 else "medium",
            }
        )

    total_quests_completed = await db.get_total_quests_completed(user_id)

    return ToolResult(
        success=True,
        data={
            "profile": {
                "name": profile.name,
                "quests_completed": total_quests_completed,
                "member_since": profile.created_at.isoformat(),
                "last_active": profile.last_active.isoformat(),
            },
            "active_mode": active_mode,
            "current_quest": current_quest,
            "weak_patterns": [
                {
                    "pattern_id": p.pattern_id,
                    "pattern_name": get_pattern_name(p.pattern_id),
                    "progress": p.score,
                    "quests_completed": p.solved,
                    "quests_total": p.total,
                }
                for p in weak_patterns
            ],
            "due_reviews_count": len(due_reviews),
            "alerts": alerts,
        },
    )


@tool(
    name="start_quest",
    description=(
        "Bind a curriculum problem to the active session and open the user's built-in "
        "Python 3 Code Workbench, problem statement, and local test runner. Call this "
        "immediately whenever the student asks to code or starts working on a specific "
        "problem (works cleanly in Practice, Review, and Mock Interview modes). "
        "Always pass `quest_id` (e.g. 'two_sum' or 'Two Sum') when targeting a specific "
        "problem — omitting `quest_id` assigns the next recommended problem."
    ),
    category="consolidated",
)
async def start_quest(
    db: Database,
    quest_id: str | None = None,
    pattern_id: str | None = None,
    mode: str | None = None,
    open_browser: bool = True,
    user_id: str = "default",
    session_id: str | None = None,
    allow_browser: bool = True,
    solutions_dir: Path | None = None,
    blind_mode: bool = False,
) -> ToolResult:
    """
    Smart quest assignment.

    - If quest_id: assign that specific quest
    - If pattern_id: get next uncompleted for that pattern
    - If neither: use intelligent recommendation algorithm

    :param quest_id: Specific quest to assign
    :param pattern_id: Pattern to get next quest for
    :param mode: Curriculum track ('fast_track' or 'neetcode_150'). Defaults to
        the user's active mode. Reviews/completions are shared across modes.
    :param open_browser: Whether to open LeetCode in browser
    :return: Quest details and solution file path
    """
    log = ToolLogger("start_quest")
    log.start(quest_id=quest_id, pattern_id=pattern_id)

    active_mode = mode or await _get_active_mode(db, user_id, session_id=session_id)

    # Determine which quest to assign
    if quest_id:
        # Normalize and find specific quest (aliases resolve to canonical IDs)
        quest_id = _normalize_quest_id(quest_id)
        quest = _find_quest(quest_id, active_mode)
        if not quest:
            # Try to find similar quests to suggest
            suggestions = _find_similar_quests(quest_id)
            error_msg = f"Quest '{quest_id}' not found in curriculum."
            if suggestions:
                error_msg += f" Did you mean: {', '.join(suggestions[:3])}?"
            log.error(error_msg)
            return ToolResult(
                success=False,
                error=error_msg,
            )
        quest_id = quest["id"]
    elif pattern_id:
        # Get next uncompleted for pattern
        pattern_id = _normalize_pattern_id(pattern_id)
        all_quests = _get_all_quests_for_pattern(pattern_id, active_mode)
        if not all_quests:
            return ToolResult(
                success=False,
                error=f"No quests found for pattern '{pattern_id}'",
            )

        completed = await db.get_completed_quests(user_id, pattern_id)
        tried = {c.quest_id for c in completed}
        solved = {c.quest_id for c in completed if c.success}
        unsolved = [q["id"] for q in all_quests if q["id"] not in solved]
        # A missed problem returns as a review, so an untried one comes first.
        unsolved.sort(key=lambda quest_id: quest_id in tried)
        quest = _find_quest(unsolved[0], active_mode) if unsolved else None

        if not quest:
            return ToolResult(
                success=True,
                data=None,
                message=f"All quests for pattern '{pattern_id}' are completed!",
            )
        quest_id = quest["id"]
    else:
        # Use DB-native recommendation logic.
        # With all tracks selected, home also looks in every track.
        session = await _resolve_session(db, user_id, session_id)
        selected = (session.metadata or {}).get("source") if session else None
        everything = not mode and selected == "all"
        quest = await _recommend_next_quest(
            db, user_id, None if everything else active_mode
        )
        if not quest:
            return ToolResult(
                success=False,
                error="No quests available. Either all complete or prerequisites not met.",
            )
        quest_id = quest["id"]

    # Update session with current quest (preserving metadata via targeted focus update)
    session = await _resolve_session(db, user_id, session_id)
    effective_blind = blind_mode or bool(
        session and (session.metadata or {}).get("blind_mode", False)
    )
    if session:
        if hasattr(db, "update_session_focus"):
            await db.update_session_focus(
                session.id,
                current_quest=quest_id,
                current_pattern=quest.get("pattern"),
            )
        else:
            session.current_quest = quest_id
            session.current_pattern = quest.get("pattern")
            await db.update_session(session)
    else:
        session = await db.create_session(
            user_id=user_id,
            session_type="practice",
            current_quest=quest_id,
            current_pattern=quest.get("pattern"),
        )

    # Create solution file
    target_solutions_dir = solutions_dir or _get_solutions_dir()
    solution_file, _ = ensure_quest_solution_file(
        quest, quest_id, solutions_dir=target_solutions_dir
    )

    # Open in browser if requested and runtime is interactive (not headless/web backend)
    if open_browser and allow_browser and not _is_headless() and quest.get("link"):
        with contextlib.suppress(Exception):
            webbrowser.open(quest["link"])

    pattern_slug = str(quest.get("pattern") or "")
    blind_slug = quest_id
    if pattern_slug and blind_slug.startswith(f"{pattern_slug}_"):
        blind_slug = blind_slug[len(pattern_slug) + 1 :]
    title = quest.get("title", quest_id)

    log.success(f"quest={quest_id} pattern={quest.get('pattern')}")
    return ToolResult(
        success=True,
        data={
            "quest_id": quest_id,
            "title": title,
            "difficulty": quest.get("difficulty", "medium"),
            "pattern_id": None if effective_blind else quest.get("pattern", "unknown"),
            "pattern_name": None
            if effective_blind
            else quest.get("pattern_name", "Unknown"),
            "link": quest.get("link", ""),
            "solution_file": (
                f"solutions/{blind_slug}.py" if effective_blind else str(solution_file)
            ),
            "workbench_opened": True,
            "hints_available": list(quest.get("hints", {}).keys()),
        },
        message=(
            f"Opened '{title}' in the user's built-in Python 3 Code Workbench "
            "with its problem statement and local test runner."
        ),
    )


@tool(
    name="complete_quest",
    description=(
        "Finish the current practice problem. The app decides the credit from what "
        "the student explained and coded, so you cannot choose it. If the result "
        "says that something is missing, ask only for that."
    ),
    category="consolidated",
)
async def complete_quest(
    db: Database,
    user_id: str = "default",
    session_id: str | None = None,
) -> ToolResult:
    """
    Finish the current practice problem.

    :return: What was saved, or what is still missing
    """
    log = ToolLogger("complete_quest")
    log.start()

    session = await _resolve_session(db, user_id, session_id)
    if not session or not session.current_quest:
        error_msg = "No quest currently assigned. Use start_quest first."
        log.error(error_msg)
        return ToolResult(success=False, error=error_msg)
    if session.metadata.get("review_queue"):
        return ToolResult(success=False, error="Use record_review in a review.")
    quest = _find_quest(session.current_quest)
    if not quest:
        error_msg = f"Quest '{session.current_quest}' not found in curriculum"
        log.error(error_msg)
        return ToolResult(success=False, error=error_msg)

    attempt = await session_attempt(db, session)
    assert attempt is not None
    result = await finish_attempt(
        db, user_id, attempt.id, attempt.outcome or "progressed"
    )
    response = await finish_message(db, result)
    pattern_id = str(quest.get("pattern", "unknown"))
    response.data |= {
        "quest_id": attempt.quest_id,
        "title": quest.get("title", attempt.quest_id),
        "pattern_id": pattern_id,
    }
    if result.status != "recorded":
        return response

    await db.update_session_focus(session.id, current_quest=None)
    percent = await _pattern_score(db, user_id, pattern_id, session.id)
    response.data |= {
        "pattern_progress": percent,
        "quests_completed": await db.get_total_quests_completed(user_id),
        "note_suggestion": None,
    }
    if percent >= NOTE_SUGGESTION_THRESHOLD:
        start = int((session.metadata or {}).get("start_progress", 0))
        should_create, reason = should_create_note(
            pattern_id,
            percent,
            session_messages=len(await db.get_messages(session.id)),
            progress_gain=max(0, percent - start),
        )
        if should_create:
            response.data["note_suggestion"] = {
                "pattern_id": pattern_id,
                "reason": reason,
                "action": "Consider creating a pattern note to solidify learning",
            }
    log.success(f"quest={attempt.quest_id} credit={result.credit}")
    return response


@tool(
    name="get_hint",
    description="Get adaptive hint for current quest based on progress level.",
    category="consolidated",
)
async def get_hint(
    db: Database,
    level: str = "auto",
    user_id: str = "default",
    session_id: str | None = None,
) -> ToolResult:
    """
    Get a hint for the current quest.

    :param level: Hint level - 'low', 'medium', 'high', or 'auto' (based on progress)
    :return: Hint text and metadata
    """
    # Get current quest
    session = await _resolve_session(db, user_id, session_id)
    if not session or not session.current_quest:
        return ToolResult(
            success=False,
            error="No quest currently assigned",
        )

    quest = _find_quest(session.current_quest)
    if not quest:
        return ToolResult(
            success=False,
            error=f"Quest '{session.current_quest}' not found",
        )

    hints = quest.get("hints", {})
    if not hints:
        return ToolResult(
            success=False,
            error="No hints available for this quest",
        )

    # Determine hint level
    if level == "auto":
        pattern_id = quest.get("pattern", "unknown")
        current_progress = await _pattern_score(db, user_id, pattern_id, session.id)

        if current_progress >= NOTE_SUGGESTION_THRESHOLD:
            level = "high"
        elif current_progress >= 40:
            level = "medium"
        else:
            level = "low"

    hint_text = hints.get(level)
    if not hint_text:
        # Fall back to any available hint
        level = list(hints.keys())[0]
        hint_text = hints[level]

    return ToolResult(
        success=True,
        data={
            "quest_id": session.current_quest,
            "level": level,
            "hint": hint_text,
            "available_levels": list(hints.keys()),
        },
        message=f"Hint ({level}): {hint_text[:50]}...",
    )


@tool(
    name="set_curriculum_mode",
    description=(
        "Switch the active curriculum track. 'fast_track' is the Google-breadth "
        "core; 'neetcode_150' is the additive depth track (NeetCode 150 problems "
        "not in breadth). Affects which problems are recommended/listed. "
        "Completed problems and spaced-repetition reviews carry across both tracks."
    ),
    category="consolidated",
)
async def set_curriculum_mode(
    db: Database,
    mode: str,
    user_id: str = "default",
    session_id: str | None = None,
) -> ToolResult:
    """
    Set the user's active curriculum track.

    :param mode: 'fast_track' (breadth) or 'neetcode_150' (depth).
    :return: Confirmation of the active mode.
    """
    if mode not in SELECTABLE_CURRICULUM_MODES:
        return ToolResult(
            success=False,
            error=(
                f"Invalid mode '{mode}'. Choose one of: "
                f"{', '.join(sorted(SELECTABLE_CURRICULUM_MODES))}."
            ),
        )

    await _set_active_mode(db, mode, user_id, session_id=session_id)
    return ToolResult(
        success=True,
        data={"active_mode": mode},
        message=f"Curriculum track set to '{mode}'. Reviews carry across tracks.",
    )
