"""Tools that record what the learner explained and which solutions were shown.

The coach reports what it saw. ``domain.credit`` decides what it is worth.
"""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from ..domain.credit import POINTS, is_independent, known_points
from ..domain.result_card import LABELS
from ..services.attempts import (
    FinishResult,
    answer_message,
    finished_today,
    is_about_another_question,
    record_points,
    record_solution_shown,
    session_attempt,
    shown_solutions,
)
from ..services.practice import current, practice_activity
from ..storage.db import Database
from ..storage.models import Attempt
from .registry import ToolResult, tool

SolutionKind = Literal[
    "algorithm", "pseudocode", "code", "walkthrough", "saved_solution"
]
Point = Literal["approach", "why", "edge_cases", "complexity"]

MissReason = Literal["approach", "why", "edge_cases", "complexity", "code"]

_NO_PROBLEM = "No problem is open. Call start_quest first."
_NOT_AN_ANSWER = "That message is not an answer to this question."


class ShowSolutionInput(BaseModel):
    kind: SolutionKind = Field(description="What you are about to show")


class SuggestMissInput(BaseModel):
    reason: MissReason = Field(description="The part where the student is stuck")


class RecordExplanationInput(BaseModel):
    points: list[Point] = Field(
        min_length=1,
        description="Only the points that this one student message shows",
    )
    messages_ago: int = Field(
        default=0,
        ge=0,
        le=5,
        description=(
            "Which student message shows the points. 0 is the current message, "
            "1 is the student message before it."
        ),
    )


async def _attempt(db: Database, session_id: str | None) -> Attempt | None:
    session = await db.get_session(session_id) if session_id else None
    return await session_attempt(db, session) if session else None


async def _points(db: Database, attempt: Attempt) -> dict[str, list[str]]:
    others = await db.get_attempts(attempt.user_id, attempt.quest_id)
    known = known_points(attempt, [a for a in others if a.id != attempt.id])
    return {
        "accepted": [p for p in POINTS if p in known],
        "missing": [p for p in POINTS if p not in known],
    }


async def finish_message(db: Database, result: FinishResult) -> ToolResult:
    """Tell the coach what was saved, or what is still missing."""
    data, message = asdict(result), result.message
    if result.status != "recorded" and (
        attempt := await db.get_attempt(result.attempt_id)
    ):
        data |= await _points(db, attempt)
        message += (
            f" Not finished yet. Still to explain: {', '.join(data['missing'])}. "
            "A run that passes the tests is also enough. Ask only for what is missing."
        )
        data["message"] = message
    return ToolResult(success=True, data=data, message=message)


@tool(
    name="show_solution",
    description=(
        "Record that you are about to show the student the solution of the open "
        "problem. Call it alone, before any solution text: the complete algorithm, "
        "pseudocode, code or a full walkthrough, also when several hints together "
        "give the full algorithm. Do not call it for questions, clarifications, "
        "single hints, or naming a data structure. It costs the student nothing. "
        "They can recall the solution on their own from tomorrow."
    ),
    category="consolidated",
    args_schema=ShowSolutionInput,
)
async def show_solution(
    db: Database, kind: SolutionKind, session_id: str | None = None
) -> ToolResult:
    """Record a shown solution in the open attempt."""
    attempt = await _attempt(db, session_id)
    if attempt is None:
        return ToolResult(success=False, error=_NO_PROBLEM)
    await record_solution_shown(db, attempt.id, kind)
    return ToolResult(success=True, message="Recorded. Now show it.")


@tool(
    name="record_explanation",
    description=(
        "Record which parts of the open problem the student's messages explain "
        "correctly. Call it in the same turn, each time a part is correct. If an "
        "earlier message already showed a part, pass messages_ago. "
        "approach: an efficient idea that gives the right answer for every valid "
        "input. A brute force does not count, nor does plain recursion that solves "
        "the same subproblem again. It need not be the fastest idea. An exhaustive "
        "search counts only if the output lists every result, such as all subsets. "
        "why: why that idea is correct. "
        "edge_cases: at least one edge case and what happens. complexity: both time "
        "and space. All parts must be about that one approach: parts about a wrong "
        "idea or a brute force do not count, also in a later message. "
        "First look for a small input that breaks the idea. If you "
        "find one, do not record that part. A missing detail, such as a base case, or "
        "loose wording is not wrong: record the part and ask about the detail. "
        "Judge the meaning only: short, dictated, informal or unpunctuated "
        "answers count. Do not record a guess, a question, 'I get it', or something "
        "that you said and the student only agreed to."
    ),
    category="consolidated",
    args_schema=RecordExplanationInput,
)
async def record_explanation(
    db: Database,
    points: list[Point],
    messages_ago: int = 0,
    session_id: str | None = None,
    turn_id: str | None = None,
    turn_started_at: datetime | None = None,
) -> ToolResult:
    """Record explanation points at the time when the learner sent the message."""
    session = await db.get_session(session_id or "")
    said_at = turn_started_at or datetime.now()
    if messages_ago and session and session.current_quest:
        earlier = await answer_message(db, session, messages_ago)
        if earlier is None:
            return ToolResult(success=False, error=_NOT_AN_ANSWER)
        turn_id, said_at = earlier.turn_id, earlier.created_at
    elif session and is_about_another_question(session, turn_id):
        # The coach opened this problem after the message.
        return ToolResult(success=False, error=_NOT_AN_ANSWER)
    item = current(session) if session else None
    lesson = bool(item and item.get("activity") == "relearning")
    if lesson and item:
        await practice_activity(db, session_id or "", item["key"], "explained", turn_id)
    attempt = await _attempt(db, session_id)
    if lesson and (attempt is None or attempt.status != "open"):
        # The review result stands. The lesson only prepares the next recall.
        return ToolResult(
            success=True,
            message="Noted in this lesson. The next review checks it again.",
        )
    if attempt is None:
        return ToolResult(success=False, error=_NO_PROBLEM)
    attempt = await record_points(
        db, attempt.id, list(points), message_id=turn_id or "", said_at=said_at
    )
    data: dict = await _points(db, attempt)
    data["independent"] = is_independent(said_at, await shown_solutions(db, attempt))
    if data["missing"]:
        message = (
            "Saved. Do not ask for the accepted points again. "
            f"Still open: {', '.join(data['missing'])}."
        )
    else:
        message = "All four points are accepted. The student can finish now."
    return ToolResult(success=True, data=data, message=message)


@tool(
    name="suggest_miss",
    description=(
        "Ask the student on the screen if they want to stop and revisit the open "
        "problem tomorrow. Call it after two different nudges did not help, or when "
        "the student wants to stop. It records nothing: only the student can decide. "
        "Never say that a miss is recorded."
    ),
    category="consolidated",
    args_schema=SuggestMissInput,
)
async def suggest_miss(
    db: Database, reason: MissReason, session_id: str | None = None
) -> ToolResult:
    """Offer a miss to the learner. Record no evidence and no result."""
    # A learner who is stuck from the start has no attempt yet. The answer needs one.
    attempt = await _attempt(db, session_id)
    if attempt is None or attempt.status != "open":
        return ToolResult(success=False, error=_NO_PROBLEM)
    if await finished_today(db, attempt):
        return ToolResult(
            success=False, error="The student already finished this problem today."
        )
    return ToolResult(
        success=True,
        data={"reason": reason, "label": LABELS[reason], "attempt_id": attempt.id},
        message="The student sees the question now. Nothing is recorded.",
    )
