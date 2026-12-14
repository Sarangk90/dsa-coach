"""Durable attempt receipts and the session's review checkpoint."""

import json
from collections.abc import Awaitable, Callable
from dataclasses import asdict
from datetime import date
from typing import Any
from uuid import uuid4

from ..curriculum import resolve_canonical_quest_id
from ..storage.db import Database
from ..storage.models import Session
from .progress_recorder import ReviewOutcome, record_review_result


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


async def review(
    db: Database,
    user: str,
    quest_id: str,
    *,
    session_id: str | None,
    success: bool,
    hints_used: int,
    next_review_in_days: int | None,
    key: str | None = None,
) -> ReviewOutcome | None:
    async with db.transaction():
        s = await db.get_session(session_id) if session_id else None
        if session_id and (not s or s.user_id != user):
            raise AttemptConflictError("Session unavailable")
        q = resolve(s, quest_id) if s else resolve_canonical_quest_id(quest_id)
        meta = s.metadata if s else {}
        queue = meta.get("review_queue", [])
        item = next((i for i in queue if i["quest_id"] == q), None)
        if item:
            if key and key != item["key"]:
                raise AttemptConflictError("Attempt changed. Reload this session.")
            key = item["key"]
            hints_used = max(hints_used, item["hints"])
        fields = {
            "quest_id": q,
            "success": success,
            "hints_used": hints_used,
            "days": next_review_in_days,
            "session_id": session_id,
        }

        async def write() -> dict:
            if item and (
                item["status"] != "pending"
                or current(s) != item
                or meta.get("warmup_state") in {"paused", "done"}
                or (success and item.get("activity") == "relearning")
                or meta.get("mock_started_at")
            ):
                raise AttemptConflictError("This attempt has ended.")
            blind = (
                bool(meta.get("blind_mode") and item and not item.get("revealed"))
                if s
                else None
            )
            outcome = await record_review_result(
                db,
                user,
                q,
                success=success,
                hints_used=hints_used,
                next_review_in_days=next_review_in_days,
                was_blind=blind,
                recognition_recorded=bool(item and item.get("recognized")),
            )
            if not outcome:
                return {}
            if item and s:
                item.update(
                    status=("assisted" if hints_used else "independent")
                    if success
                    else "miss",
                    memory_summary=outcome.memory_summary,
                    next_review_date=outcome.next_review_date,
                )
                patch: dict[str, Any] = {"review_queue": queue}
                if all(i["status"] != "pending" for i in queue):
                    patch["warmup_state"] = "done"
                    if (
                        meta.get("daily")
                        and meta.get("study_date") == date.today().isoformat()
                    ):
                        await close_today(db, user)
                await db.update_session_metadata(s.id, patch)
            return asdict(outcome)

        saved = await once(db, user, "review", key, fields, write)
        return ReviewOutcome(**saved) if saved else None
