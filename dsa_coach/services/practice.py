"""Durable attempt receipts and the session's review checkpoint."""

import json
from collections.abc import Awaitable, Callable
from dataclasses import asdict
from datetime import date
from typing import TYPE_CHECKING, Any
from uuid import uuid4

from ..curriculum import resolve_canonical_quest_id
from ..storage.db import Database
from ..storage.models import Session

if TYPE_CHECKING:
    from .attempts import FinishResult


class AttemptConflictError(ValueError):
    pass


async def once(
    db: Database,
    user: str,
    operation: str,
    key: str | None,
    fields: dict,
    write: Callable[[], Awaitable[dict]],
) -> dict:
    if not key:
        return await write()
    identity = (user, operation, key)
    encoded = json.dumps(fields, sort_keys=True)
    async with db.transaction():
        async with db.conn.execute(
            "SELECT outcome,result FROM attempt_receipts WHERE user_id=? AND operation=? AND attempt_key=?",
            identity,
        ) as cursor:
            row = await cursor.fetchone()
        if row:
            if row[0] != encoded:
                raise AttemptConflictError(
                    "This attempt already has a different result. Reload the saved attempt."
                )
            return dict(json.loads(row[1]))
        result = await write()
        if result:
            await db.conn.execute(
                "INSERT INTO attempt_receipts(user_id,operation,attempt_key,outcome,result) VALUES (?,?,?,?,?)",
                (*identity, encoded, json.dumps(result)),
            )
        return result


def slot(qid: str, title: str) -> dict:
    return {
        "quest_id": qid,
        "title": title,
        "key": str(uuid4()),
        "status": "pending",
        "hints": 0,
    }


def current(s: Session) -> dict[str, Any] | None:
    return next(
        (
            x
            for x in s.metadata.get("review_queue", [])
            if x["quest_id"] == s.current_quest
        ),
        None,
    )


def resolve(s: Session, ref: str) -> str:
    for item in s.metadata.get("review_queue", []):
        if ref in (item["key"], item["quest_id"]):
            return str(item["quest_id"])
    if s.metadata.get("review_queue"):
        raise AttemptConflictError(
            "This question is outside the active practice. Reload your session."
        )
    return resolve_canonical_quest_id(ref)


async def close_today(db: Database, user: str) -> None:
    await db.get_or_create_profile(user)
    await db.conn.execute(
        "UPDATE user_profiles SET warmup_closed_date=? WHERE id=?",
        (date.today().isoformat(), user),
    )


async def practice_activity(
    db: Database, sid: str, key: str, action: str, turn: str | None = None
) -> Session:
    """Record exposure or guided evidence, independently of the assessment receipt."""
    async with db.transaction():
        s = await db.get_session(sid)
        if (
            not s
            or s.metadata.get("mock_started_at")
            or not (item := current(s))
            or key != item["key"]
        ):
            raise AttemptConflictError("This practice question is no longer active.")
        patch: dict[str, Any] = {"review_queue": s.metadata["review_queue"]}
        if action == "relearn":
            from .attempts import record_solution_shown, session_attempt

            if attempt := await session_attempt(db, s):
                await record_solution_shown(db, attempt.id, "walkthrough")
            if item["status"] == "pending":
                item["hints"] = max(1, item["hints"])
            item.setdefault("lesson_turn", turn)
            item.update(activity="relearning", revealed=True)
            patch["blind_mode"] = False
        elif item.get("activity") == "relearning" and action in {"explained", "tested"}:
            item[action] = turn or True
        else:
            raise AttemptConflictError("Start a lesson first.")
        saved = await db.update_session_metadata(sid, patch)
        assert saved
        return saved


async def mark_help(db: Database, sid: str, reveal: bool = False) -> None:
    async with db.transaction():
        s = await db.get_session(sid)
        if not s or not (item := current(s)) or item["status"] != "pending":
            return
        item["hints"] += 1
        if reveal:
            item["revealed"] = True
        await db.update_session_metadata(
            sid, {"review_queue": s.metadata["review_queue"]}
        )


_ITEM_STATUS = {
    None: "miss",
    "learning": "assisted",
    "self_reported": "self_reported",
}


async def review(
    db: Database,
    user: str,
    quest_id: str,
    *,
    session_id: str | None,
    success: bool,
    hints_used: int = 0,  # no effect: the evidence decides the credit
    next_review_in_days: int | None = None,
    key: str | None = None,
    outcome: str | None = None,
) -> "FinishResult | None":
    """Finish a review and move its question. ``None`` if there is nothing to review."""
    from .attempts import (
        FinishResult,
        finish_attempt,
        record_miss,
        record_self_report,
        session_attempt,
    )

    outcome = outcome or ("progressed" if success else "missed")
    async with db.transaction():
        s = await db.get_session(session_id) if session_id else None
        if session_id and (not s or s.user_id != user):
            raise AttemptConflictError("Session unavailable")
        q = resolve(s, quest_id) if s else resolve_canonical_quest_id(quest_id)
        meta = s.metadata if s else {}
        queue = meta.get("review_queue", [])
        item = next((i for i in queue if i["quest_id"] == q), None)
        if s is None or item is None:
            if not await db.get_quest_completion(user, q):
                return None

            async def write() -> dict:
                record = record_miss if outcome == "missed" else record_self_report
                return asdict(await record(db, user, q))

            fields = {"quest_id": q, "outcome": outcome, "session_id": session_id}
            return FinishResult(**await once(db, user, "review", key, fields, write))

        if key and key != item["key"]:
            raise AttemptConflictError("Attempt changed. Reload this session.")
        attempt = await db.get_attempt(item["key"])
        finished = attempt is not None and attempt.status == "finished"
        if not finished:
            if (
                item["status"] != "pending"
                or current(s) != item
                or meta.get("warmup_state") in {"paused", "done"}
                or meta.get("mock_started_at")
            ):
                raise AttemptConflictError("This attempt has ended.")
            attempt = await session_attempt(db, s)
        assert attempt is not None
        result = await finish_attempt(
            db, user, attempt.id, outcome, next_review_in_days=next_review_in_days
        )
        if finished or result.status != "recorded":
            return result
        item.update(
            status=_ITEM_STATUS.get(result.credit, "independent"),
            memory_summary=result.memory_summary,
            next_review_date=result.next_review_date,
        )
        patch: dict[str, Any] = {"review_queue": queue}
        if all(i["status"] != "pending" for i in queue):
            patch["warmup_state"] = "done"
            if meta.get("daily") and meta.get("study_date") == date.today().isoformat():
                await close_today(db, user)
        await db.update_session_metadata(s.id, patch)
        return result
