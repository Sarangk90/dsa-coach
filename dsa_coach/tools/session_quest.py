"""Session & Quest tools (4): get_dashboard, start_quest, complete_quest, get_hint."""

from __future__ import annotations

import contextlib
import os
import webbrowser
from pathlib import Path

from ..constants import NOTE_SUGGESTION_THRESHOLD
from ..curriculum import get_pattern_name
from ..logging_config import ToolLogger
from ..services.progress_recorder import record_solve
from ..solution import ensure_quest_solution_file
from ..storage.db import Database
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
    all_progress = await db.get_all_pattern_progress(user_id)
    weak_patterns = (
        [] if effective_blind else sorted(all_progress, key=lambda p: p.progress)[:5]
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

    # Get total quests completed (derived from quest_completions - source of truth)
    total_quests_completed = await db.get_total_quests_completed(user_id)

    active_mode = await _get_active_mode(db, user_id, session_id=session_id)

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
                    "progress": p.progress,
                    "quests_completed": p.quests_completed,
                    "quests_total": p.quests_total,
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
        completed_ids = {c.quest_id for c in completed}

        quest = None
        for q in all_quests:
            if q["id"] not in completed_ids:
                quest = _find_quest(q["id"], active_mode)
                break

        if not quest:
            return ToolResult(
                success=True,
                data=None,
                message=f"All quests for pattern '{pattern_id}' are completed!",
            )
        quest_id = quest["id"]
    else:
        # Use DB-native recommendation logic.
        quest = await _recommend_next_quest(db, user_id, active_mode)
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
    description="Mark current quest as complete. Automatically logs activity, checks for milestones, and suggests note creation if appropriate.",
    category="consolidated",
)
async def complete_quest(
    db: Database,
    success: bool = True,
    time_minutes: int | None = None,
    hints_used: int = 0,
    user_id: str = "default",
    session_id: str | None = None,
) -> ToolResult:
    """
    Complete current quest with INTERNAL hooks.

    The actual recording (completion record, practice event, derived stats,
    daily log, mastery milestone) is delegated to
    ``dsa_coach.services.progress_recorder.record_solve`` - the same function
    the dashboard's "Log a solve" action uses, so the two surfaces can never
    disagree about scheduling, derived progress, or milestones. This tool
    keeps only the agent-specific concerns: resolving the quest from session
    state, and the note-suggestion hook (mentorship text only the agent
    delivers).

    Hooks (deterministic, always execute):
    1. log_session_activity - Always logs problems solved
    2. check_milestone - Awards milestone if progress >= 80
    3. check_note_creation - Suggests note if progress >= 70

    :param success: Whether the quest was solved successfully
    :param time_minutes: Time taken in minutes (optional)
    :param hints_used: Number of hints used
    :return: Updated progress, milestone info, and note suggestions
    """
    log = ToolLogger("complete_quest")
    log.start(success=success, time_minutes=time_minutes, hints_used=hints_used)

    # Get current quest from session
    session = await _resolve_session(db, user_id, session_id)

    if not session or not session.current_quest:
        error_msg = "No quest currently assigned. Use start_quest first."
        log.error(error_msg)
        return ToolResult(
            success=False,
            error=error_msg,
        )

    active_mode = await _get_active_mode(db, user_id, session_id=session.id)
    outcome = await record_solve(
        db,
        user_id,
        session.current_quest,
        success=success,
        time_minutes=time_minutes,
        hints_used=hints_used,
        mode=active_mode,
    )
    if outcome is None:
        error_msg = f"Quest '{session.current_quest}' not found in curriculum"
        log.error(error_msg)
        return ToolResult(
            success=False,
            error=error_msg,
        )

    if outcome.already_completed:
        # Quest already completed - reject with clear message
        log.logger.info(
            f"RE_COMPLETION_REJECTED | quest={outcome.quest_id} "
            f"original_completion={outcome.completed_at.isoformat()}"
        )
        # Clear current quest since they're "done" with it
        if hasattr(db, "update_session_focus"):
            await db.update_session_focus(session.id, current_quest=None)
        else:
            session.current_quest = None
            await db.update_session(session)

        return ToolResult(
            success=True,  # Not an error, just already done
            data={
                "quest_id": outcome.quest_id,
                "already_completed": True,
                "original_completion": outcome.completed_at.isoformat(),
                "message": "This quest was already completed. Progress unchanged.",
            },
            message=f"Quest '{outcome.title}' was already completed on "
            f"{outcome.completed_at.strftime('%Y-%m-%d')}. "
            "No changes made to progress.",
        )

    # Clear current quest without clobbering metadata
    if hasattr(db, "update_session_focus"):
        await db.update_session_focus(session.id, current_quest=None)
    else:
        session.current_quest = None
        await db.update_session(session)

    # ============================================
    # HOOK 1: Log Session Activity (ALWAYS - the write itself happens inside
    # record_solve; this just surfaces it in the tool logs)
    # ============================================
    log.hook_executed("log_session_activity", f"problems=1 time={time_minutes}m")

    # ============================================
    # HOOK 2: Check Milestone (CONDITIONAL - awarding itself happens inside
    # record_solve; this just surfaces the outcome in the tool logs)
    # ============================================
    if outcome.milestone_awarded:
        log.hook_executed(
            "check_milestone", f"AWARDED pattern_mastered for {outcome.pattern_id}"
        )
    else:
        log.hook_executed(
            "check_milestone", f"skipped (progress={outcome.pattern_progress})"
        )

    # ============================================
    # HOOK 3: Check Note Creation (CONDITIONAL, agent-only: produces
    # mentorship text, so it stays here rather than in the shared service)
    # ============================================
    note_suggestion = None
    if outcome.pattern_progress >= NOTE_SUGGESTION_THRESHOLD:
        session_messages = len(await db.get_messages(session.id))
        start_progress = int((session.metadata or {}).get("start_progress", 0))
        progress_gain = max(0, outcome.pattern_progress - start_progress)
        should_create, reason = should_create_note(
            outcome.pattern_id,
            outcome.pattern_progress,
            session_messages=session_messages,
            progress_gain=progress_gain,
        )
        if should_create:
            note_suggestion = {
                "pattern_id": outcome.pattern_id,
                "reason": reason,
                "action": "Consider creating a pattern note to solidify learning",
            }
            log.hook_executed(
                "check_note_creation", f"suggested for {outcome.pattern_id}"
            )
        else:
            log.hook_executed("check_note_creation", f"skipped: {reason}")
    else:
        log.hook_executed(
            "check_note_creation",
            f"skipped (progress < {NOTE_SUGGESTION_THRESHOLD})",
        )

    log.success(f"quest={outcome.quest_id} progress={outcome.pattern_progress}%")
    return ToolResult(
        success=True,
        data={
            "quest_id": outcome.quest_id,
            "title": outcome.title,
            "pattern_id": outcome.pattern_id,
            "pattern_progress": outcome.pattern_progress,
            "quests_completed": outcome.total_quests_completed,
            # Hook results
            "activity_logged": True,
            "milestone_awarded": outcome.milestone_awarded,
            "note_suggestion": note_suggestion,
        },
        message=f"Quest complete! Pattern progress: {outcome.pattern_progress}%",
    )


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
        pattern_progress = await db.get_pattern_progress(user_id, pattern_id)
        current_progress = pattern_progress.progress if pattern_progress else 0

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
