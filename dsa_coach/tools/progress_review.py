"""Progress & Review tools (5): get_progress_summary, record_review, reschedule_review, manage_solution, review_code."""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path
from typing import Literal

from ..curriculum import get_pattern_name, get_problem_name
from ..domain.credit import has_implementation
from ..domain.review_scheduling import anchor_relative_interval
from ..services.attempts import (
    finish_attempt,
    open_practice,
    record_solution_shown,
    session_attempt,
)
from ..services.practice import current, review
from ..solution import ensure_quest_solution_file
from ..storage.db import Database
from .evidence import finish_message
from .quest_helpers import (
    _find_quest,
    _get_solutions_dir,
    _normalize_quest_id,
    _resolve_canonical_quest_id,
)
from .registry import ToolResult, tool


@tool(
    name="get_progress_summary",
    description="Get comprehensive progress including recent activity and due reviews.",
    category="consolidated",
)
async def get_progress_summary(
    db: Database,
    days: int = 7,
    user_id: str = "default",
) -> ToolResult:
    """
    Get comprehensive progress summary.

    :param days: Number of days to look back for activity
    :return: Activity summary, due reviews, and patterns worked
    """
    # Get all completed quests
    completions = await db.get_completed_quests(user_id)

    # Filter to recent days
    cutoff = datetime.now() - timedelta(days=days)
    recent = [c for c in completions if c.success and c.completed_at >= cutoff]

    # Group by day
    by_day: dict[str, list[dict]] = {}
    for c in recent:
        day_key = c.completed_at.date().isoformat()
        if day_key not in by_day:
            by_day[day_key] = []
        by_day[day_key].append(
            {
                "quest_id": c.quest_id,
                "quest_name": get_problem_name(c.quest_id),
                "pattern": c.pattern_id,
                "pattern_name": get_pattern_name(c.pattern_id),
                "hints_used": c.hints_used,
                "time_minutes": c.time_minutes,
            }
        )

    # Get patterns worked
    patterns_worked = [
        {"pattern_id": p, "pattern_name": get_pattern_name(p)}
        for p in {c.pattern_id for c in recent}
    ]

    # Get due reviews
    due_reviews_list = await db.get_due_reviews(user_id)
    due_reviews = []
    for completion in due_reviews_list:
        due_reviews.append(
            {
                "quest_id": completion.quest_id,
                "quest_name": get_problem_name(completion.quest_id),
                "pattern": completion.pattern_id,
                "pattern_name": get_pattern_name(completion.pattern_id),
                "last_reviewed": completion.last_reviewed.isoformat()
                if completion.last_reviewed
                else None,
                "review_count": completion.review_count,
            }
        )

    # Get weekly stats
    weekly = await db.get_weekly_activity(user_id)

    return ToolResult(
        success=True,
        data={
            "period_days": days,
            "quests_completed": len(recent),
            "patterns_worked": patterns_worked,
            "active_days": len(by_day),
            "by_day": by_day,
            "due_reviews": due_reviews,
            "due_reviews_count": len(due_reviews),
            "weekly_stats": weekly,
        },
    )


@tool(
    name="record_review",
    description=(
        "Finish a spaced repetition review. Call this when the student has "
        "finished reviewing a due problem - before telling them it is saved or "
        "mentioning the next review date. The app decides the credit from what "
        "the student explained and coded, so you cannot choose it. If the "
        "result says that something is missing, ask only for that. Pass "
        "next_review_in_days (days from today, e.g. 1 for tomorrow) only if "
        "the student explicitly asks for a specific timing."
    ),
    category="consolidated",
)
async def record_review(
    db: Database,
    quest_id: str,
    success: bool = True,
    user_id: str = "default",
    next_review_in_days: int | None = None,
    session_id: str | None = None,
) -> ToolResult:
    """
    Finish a spaced repetition review.

    :param quest_id: The quest that was reviewed
    :param success: False only if the student confirmed that they missed it
    :param next_review_in_days: Explicit override for when to review this again
        (days from today, e.g. 1 for "tomorrow"). Only set this when the student
        explicitly asks for specific timing, not for a normal review.
    :return: What was saved, or what is still missing
    """
    if next_review_in_days is not None and next_review_in_days < 0:
        return ToolResult(
            success=False,
            error="next_review_in_days must be 0 or greater",
        )

    session = await db.get_session(session_id) if session_id else None
    if session and session.metadata.get("review_queue"):
        outcome = await review(
            db,
            user_id,
            quest_id,
            success=success,
            next_review_in_days=next_review_in_days,
            session_id=session_id,
        )
        assert outcome is not None
        return await finish_message(db, outcome)

    canonical = _resolve_canonical_quest_id(quest_id)
    if not await db.get_quest_completion(user_id, canonical):
        return ToolResult(
            success=False, error=f"Quest '{canonical}' not found in completions"
        )
    if not success:
        return ToolResult(
            success=False,
            error=(
                "You cannot record a miss here. Tell the student to use the Miss "
                "button if they want to revisit this problem tomorrow."
            ),
        )
    attempt = await open_practice(
        db, user_id, canonical, session_id=session_id, source="fast_track"
    )
    result = await finish_attempt(
        db,
        user_id,
        attempt.id,
        "progressed",
        next_review_in_days=next_review_in_days,
    )
    return await finish_message(db, result)


@tool(
    name="reschedule_review",
    description=(
        "Move a quest's next spaced-repetition review to a different number "
        "of days from today (next_review_in_days: 0 = today, 1 = tomorrow, "
        "etc.), WITHOUT recording that a review happened. Use this when the "
        "student wants to push a due or upcoming review earlier or later "
        "(e.g. 'let's do two-sum again tomorrow instead' or 'push this to "
        "next week') - not after they've actually practiced it (use "
        "record_review for that)."
    ),
    category="consolidated",
)
async def reschedule_review(
    db: Database,
    quest_id: str,
    next_review_in_days: int,
    user_id: str = "default",
    session_id: str | None = None,
) -> ToolResult:
    """
    Move a quest's next review date without recording a review.

    :param quest_id: The quest whose review schedule should move
    :param next_review_in_days: Days from today the review should land on
        (0 = today, 1 = tomorrow, etc.)
    :return: The quest's new next-review date
    """
    if next_review_in_days < 0:
        return ToolResult(
            success=False,
            error="next_review_in_days must be 0 or greater",
        )

    quest_id = _resolve_canonical_quest_id(quest_id)

    async with db.transaction():
        completion = await db.get_quest_completion(user_id, quest_id)
        if not completion:
            return ToolResult(
                success=False,
                error=f"Quest '{quest_id}' not found in completions",
            )

        today = datetime.now().date()
        anchor = (completion.last_reviewed or completion.completed_at).date()
        completion.next_review_in = anchor_relative_interval(
            next_review_in_days, anchor=anchor, today=today
        )

        next_review_date = today + timedelta(days=next_review_in_days)
        if session_id:
            session = await db.get_session(session_id)
            if not session or session.user_id != user_id:
                return ToolResult(success=False, error="Session unavailable")
            if session.metadata.get("review_queue"):
                item = current(session)
                if (
                    not item
                    or item["quest_id"] != quest_id
                    or session.metadata.get("warmup_state") == "paused"
                    or session.metadata.get("mock_started_at")
                ):
                    return ToolResult(success=False, error="Review unavailable")
                item["next_review_date"] = next_review_date.isoformat()
                await db.update_session_metadata(
                    session_id, {"review_queue": session.metadata["review_queue"]}
                )
        await db.upsert_quest_completion(completion)

    return ToolResult(
        success=True,
        data={
            "quest_id": quest_id,
            "next_review_in_days": next_review_in_days,
            "next_review_date": next_review_date.isoformat(),
        },
        message=(
            f"Next review for {quest_id} moved to "
            f"{next_review_date.isoformat()} ({next_review_in_days} day(s) "
            "from today)."
        ),
    )


async def _record_saved_solution(
    db: Database, user_id: str, session_id: str | None, quest_id: str, path: Path
) -> None:
    """Record that a saved solution was opened, if it is a real solution."""
    code = path.read_text()
    session = await db.get_session(session_id) if session_id else None
    item = current(session) if session else None
    if session and item and item["quest_id"] == quest_id:
        attempt = await session_attempt(db, session)
        if attempt and has_implementation(code):
            await record_solution_shown(db, attempt.id, "saved_solution", code=code)
    elif await db.get_quest_completion(user_id, quest_id):
        await open_practice(
            db,
            user_id,
            quest_id,
            session_id=session_id,
            source="fast_track",
            saved_code=code,
            saved_at=datetime.fromtimestamp(path.stat().st_mtime),
        )


@tool(
    name="manage_solution",
    description="Create, read, list, or get template for solution files.",
    category="consolidated",
)
async def manage_solution(
    db: Database,
    action: Literal["create", "read", "list", "template"],
    quest_id: str | None = None,
    solutions_dir: Path | None = None,
    blind_mode: bool = False,
    user_id: str = "default",
    session_id: str | None = None,
) -> ToolResult:
    """
    Unified solution file management.

    :param action: What to do - create, read, list, or template
    :param quest_id: Quest ID (required for create/read/template)
    :return: Action result
    """
    target_dir = solutions_dir or _get_solutions_dir()

    if action == "list":
        if not target_dir.exists():
            return ToolResult(
                success=True,
                data=[],
                message="No solutions directory found",
            )

        files = []
        for solution_file in sorted(target_dir.glob("**/*.py")):
            if solution_file.is_file():
                q_id = solution_file.stem
                parent_dir = solution_file.parent.name
                content = solution_file.read_text()

                files.append(
                    {
                        "quest_id": q_id,
                        "category": None if blind_mode else parent_dir,
                        "path": f"solutions/{q_id}.py"
                        if blind_mode
                        else str(solution_file),
                        "lines": len(content.split("\n")),
                        "size_bytes": len(content.encode("utf-8")),
                    }
                )

        return ToolResult(
            success=True,
            data=files,
            message=f"Found {len(files)} solution files",
        )

    # Other actions require quest_id
    if not quest_id:
        return ToolResult(
            success=False,
            error=f"quest_id is required for action '{action}'",
        )

    quest_id = _normalize_quest_id(quest_id)
    quest = _find_quest(quest_id)
    if not quest:
        return ToolResult(
            success=False,
            error=f"Quest '{quest_id}' not found",
        )
    # Use the canonical curriculum id so files are never created under aliases.
    quest_id = quest["id"]

    if action == "template":
        template = quest.get("template", "# No template provided\n")
        return ToolResult(
            success=True,
            data={
                "quest_id": quest_id,
                "title": quest.get("title", quest_id),
                "pattern": None if blind_mode else quest.get("pattern", "unknown"),
                "template": template,
            },
        )

    pattern = quest.get("pattern", "unknown")
    solution_file = target_dir / pattern / f"{quest_id}.py"

    # Fallback search for read
    if action == "read" and not solution_file.exists():
        found = list(target_dir.glob(f"**/{quest_id}.py"))
        if found:
            solution_file = found[0]

    if action == "read":
        if not solution_file.exists():
            return ToolResult(
                success=False,
                error=f"Solution file not found: {solution_file}",
            )

        content = solution_file.read_text()
        await _record_saved_solution(db, user_id, session_id, quest_id, solution_file)
        if blind_mode:
            content = "".join(
                line
                for line in content.splitlines(keepends=True)
                if not line.lstrip().startswith("Pattern:")
            )
        return ToolResult(
            success=True,
            data={
                "path": f"solutions/{quest_id}.py"
                if blind_mode
                else str(solution_file),
                "content": content,
                "lines": len(content.split("\n")),
                "size_bytes": len(content.encode("utf-8")),
            },
        )

    if action == "create":
        solution_file, existed = ensure_quest_solution_file(
            quest, quest_id, solutions_dir=target_dir
        )
        display_path = f"solutions/{quest_id}.py" if blind_mode else str(solution_file)
        msg = (
            f"Solution file already exists: {display_path}"
            if existed
            else f"Created solution file: {display_path}"
        )
        return ToolResult(
            success=True,
            data={
                "path": display_path,
                "existed": existed,
            },
            message=msg,
        )

    return ToolResult(
        success=False,
        error=f"Unknown action: {action}",
    )


@tool(
    name="review_code",
    description="Get context for reviewing submitted code against a quest.",
    category="consolidated",
)
async def review_code(
    db: Database,
    code: str,
    quest_id: str,
    blind_mode: bool = False,
) -> ToolResult:
    """
    Get context for code review.

    :param code: The code to review
    :param quest_id: The quest the code is for
    :return: Review context
    """
    quest_id = _normalize_quest_id(quest_id)
    quest = _find_quest(quest_id)
    if not quest:
        return ToolResult(
            success=False,
            error=f"Quest '{quest_id}' not found",
        )
    quest_id = quest["id"]

    return ToolResult(
        success=True,
        data={
            "quest_id": quest_id,
            "title": quest.get("title", quest_id),
            "pattern": None if blind_mode else quest.get("pattern", "unknown"),
            "difficulty": quest.get("difficulty", "medium"),
            "code_to_review": code,
            "review_aspects": [
                "Correctness: Does the solution handle all cases?",
                "Time Complexity: What's the Big-O?",
                "Space Complexity: How much extra memory?",
                "Edge Cases: Empty input, single element, duplicates, etc.",
                "Code Style: Readability, naming, structure",
                "Pattern Usage: Does it properly use the intended pattern?",
            ],
            "hints": {} if blind_mode else quest.get("hints", {}),
        },
        message="Ready for code review. Use the context to provide feedback.",
    )
