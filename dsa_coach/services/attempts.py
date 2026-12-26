"""Open attempts and record what the learner explained and coded.

Evidence is saved when it happens, not at the end. ``domain.credit`` holds the
rules; every function here reads and writes inside one transaction.
"""

from __future__ import annotations

from datetime import datetime
from uuid import uuid4

from ..curriculum import resolve_canonical_quest_id
from ..domain.credit import (
    POINTS,
    SOLUTION_KINDS,
    accept_points,
    accept_run,
    code_digest,
    has_implementation,
    is_changed_code,
    is_independent,
)
from ..runner import get_problem_spec
from ..storage.db import Database
from ..storage.models import Attempt, Session
from .practice import AttemptConflictError, current


def _shown_at(entry: dict) -> datetime:
    return datetime.fromisoformat(entry["at"])


async def _shown_solutions(db: Database, attempt: Attempt) -> list[datetime]:
    """Return every time a solution of this problem was shown, in any session."""
    attempts = await db.get_attempts(attempt.user_id, attempt.quest_id)
    return [_shown_at(s) for a in attempts for s in a.solutions_shown]


async def _get_attempt(db: Database, attempt_id: str) -> Attempt:
    attempt = await db.get_attempt(attempt_id)
    if attempt is None:
        raise LookupError("Unknown attempt")
    return attempt


async def _open_attempt(db: Database, attempt_id: str) -> Attempt:
    attempt = await _get_attempt(db, attempt_id)
    if attempt.status != "open":
        raise AttemptConflictError("This attempt has ended.")
    return attempt


def _with_solution(
    attempt: Attempt, kind: str, digest: str | None, now: datetime
) -> Attempt:
    shown = {"kind": kind, "at": now.isoformat(), "digest": digest}
    return attempt.model_copy(
        update={"solutions_shown": [*attempt.solutions_shown, shown]}
    )


def _is_own_work_today(attempts: list[Attempt], digest: str, now: datetime) -> bool:
    """True if the learner wrote this code independently today."""
    return any(
        a.passed_independent
        and a.passed_at is not None
        and a.passed_at.date() == now.date()
        and a.draft_code is not None
        and code_digest(a.draft_code) == digest
        for a in attempts
    )


async def open_practice(
    db: Database,
    user_id: str,
    quest_id: str,
    *,
    session_id: str | None,
    source: str,
    saved_code: str | None = None,
    blank: bool = False,
    now: datetime | None = None,
) -> Attempt:
    """Open or continue the practice attempt of a problem.

    ``saved_code`` is the solution file that the learner sees now. ``blank``
    means they chose an empty editor: what they write next is their own work,
    also if it is equal to the saved solution. The exposure stays recorded.
    """
    now = now or datetime.now()
    quest_id = resolve_canonical_quest_id(quest_id)
    async with db.transaction():
        attempt = await db.get_open_practice(user_id, quest_id)
        if attempt is None:
            attempt = Attempt(
                id=str(uuid4()),
                user_id=user_id,
                session_id=session_id,
                quest_id=quest_id,
                source=source,
                kind="practice",
                started_at=now,
            )
            await db.insert_attempt(attempt)
        if blank:
            return await _forget_shown_code(db, attempt)
        if saved_code and has_implementation(saved_code):
            completion = await db.get_quest_completion(user_id, quest_id)
            digest = code_digest(saved_code)
            attempts = await db.get_attempts(user_id, quest_id)
            known_today = any(
                s["digest"] == digest and _shown_at(s).date() == now.date()
                for s in attempt.solutions_shown
            )
            if (
                completion is not None
                and completion.success
                and digest is not None
                and not known_today
                and not _is_own_work_today(attempts, digest, now)
            ):
                attempt = _with_solution(attempt, "saved_solution", digest, now)
                await db.update_attempt(attempt)
        return attempt


async def _forget_shown_code(db: Database, attempt: Attempt) -> Attempt:
    """Clear the digests of a problem, but keep the times of exposure."""
    for a in await db.get_attempts(attempt.user_id, attempt.quest_id):
        if any(s["digest"] for s in a.solutions_shown):
            shown = [{**s, "digest": None} for s in a.solutions_shown]
            a = a.model_copy(update={"solutions_shown": shown})
            await db.update_attempt(a)
        if a.id == attempt.id:
            attempt = a
    return attempt


async def session_attempt(
    db: Database, session: Session, *, now: datetime | None = None
) -> Attempt | None:
    """Return the attempt behind a session's current question."""
    now = now or datetime.now()
    meta = session.metadata
    if not meta.get("review_queue"):
        if not session.current_quest:
            return None
        return await open_practice(
            db,
            session.user_id,
            session.current_quest,
            session_id=session.id,
            source=meta.get("source") or "fast_track",
            now=now,
        )
    item = current(session)
    if item is None:
        return None
    async with db.transaction():
        if known := await db.get_attempt(item["key"]):
            return known
        # A question from before v11 that already has its result needs no attempt.
        if item["status"] != "pending" or meta.get("mock_finished_at"):
            return None
        attempt = Attempt(
            id=item["key"],
            user_id=session.user_id,
            session_id=session.id,
            quest_id=item["quest_id"],
            source=meta.get("source") or "fast_track",
            kind="mock" if meta.get("mock_started_at") else "review",
            started_at=now,
        )
        if item.get("activity") == "relearning":
            attempt = _with_solution(attempt, "walkthrough", None, now)
        await db.insert_attempt(attempt)
        return attempt


async def record_solution_shown(
    db: Database,
    attempt_id: str,
    kind: str,
    *,
    code: str | None = None,
    now: datetime | None = None,
) -> Attempt:
    """Record that a solution was shown. It earns nothing and costs nothing."""
    if kind not in SOLUTION_KINDS:
        raise ValueError(f"Unknown solution kind: {kind}")
    async with db.transaction():
        attempt = await _get_attempt(db, attempt_id)
        digest = code_digest(code) if code else None
        attempt = _with_solution(attempt, kind, digest, now or datetime.now())
        await db.update_attempt(attempt)
        return attempt


async def record_points(
    db: Database,
    attempt_id: str,
    points: list[str],
    *,
    message_id: str,
    said_at: datetime,
) -> Attempt:
    """Record explanation points that the learner showed at ``said_at``."""
    if unknown := set(points) - set(POINTS):
        raise ValueError(f"Unknown point: {', '.join(sorted(unknown))}")
    async with db.transaction():
        attempt = await _open_attempt(db, attempt_id)
        attempt = accept_points(
            attempt,
            points,
            message_id=message_id,
            at=said_at,
            independent=is_independent(said_at, await _shown_solutions(db, attempt)),
        )
        await db.update_attempt(attempt)
        return attempt


async def record_run(
    db: Database,
    attempt_id: str,
    code: str,
    *,
    passed: bool,
    started_at: datetime,
) -> Attempt:
    """Record a run of the learner's own code. Other code changes nothing."""
    async with db.transaction():
        attempt = await _open_attempt(db, attempt_id)
        spec = get_problem_spec(attempt.quest_id)
        # A shown solution blocks only this attempt and this day. In a later
        # review, the same code from memory is a real recall.
        attempts = await db.get_attempts(attempt.user_id, attempt.quest_id)
        shown = {
            s["digest"]
            for a in attempts
            for s in a.solutions_shown
            if s["digest"]
            and (a.id == attempt.id or _shown_at(s).date() == started_at.date())
        }
        if not is_changed_code(code, spec.starter_code if spec else None, shown):
            return attempt
        attempt = accept_run(
            attempt,
            code,
            passed=passed,
            at=started_at,
            independent=is_independent(
                started_at, [_shown_at(s) for a in attempts for s in a.solutions_shown]
            ),
        )
        await db.update_attempt(attempt)
        return attempt
