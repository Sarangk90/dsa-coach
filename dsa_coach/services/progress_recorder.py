"""The only writer of completions, practice events and review dates.

``services.attempts`` decides the credit of an attempt. This module turns that
credit into memory, a next review date and one event, in one transaction.
"""

from __future__ import annotations

from datetime import date, datetime

from ..curriculum import (
    find_quest,
)
from ..domain.credit import is_earlier_solve
from ..domain.memory_decay import (
    DEFAULT_TARGET_RETENTION,
    INTERVIEW_TARGET_RETENTION,
    completion_retrievability,
    days_until_target_retention,
    initial_stability_for_solve,
    update_stability,
)
from ..domain.review_scheduling import anchor_relative_interval
from ..storage.db import Database
from ..storage.models import QuestCompletion

CLAIM_REVIEW_DAYS = 2


def retention_target(today: date, interview: date | None) -> float:
    if interview and 1 <= (interview - today).days <= 14:
        return INTERVIEW_TARGET_RETENTION
    return DEFAULT_TARGET_RETENTION


def _pattern_of(quest_id: str) -> str:
    quest = find_quest(quest_id, "fast_track") or find_quest(quest_id, "neetcode_150")
    if quest is None:
        raise LookupError(f"Unknown quest_id: {quest_id}")
    return str(quest.get("pattern", "unknown"))


async def record_result(
    db: Database,
    user_id: str,
    quest_id: str,
    *,
    credit: str | None,
    missed: bool,
    small: bool,
    was_blind: bool | None,
    attempt_id: str | None,
    due_in_days: int | None,
    now: datetime,
    passed: bool = False,
    recognition_recorded: bool = False,
) -> QuestCompletion:
    """Write one result: the event, the memory and the next review date.

    The only writer of completions and events. ``small`` means a pass with
    help or doubt: memory grows only a little. The first result of a day
    changes memory. A first miss always does. A claim never does. ``now`` is the
    time of the proof: with a newer result, an older one leaves memory alone.
    """
    today = now.date()
    async with db.transaction():
        completion = await db.get_quest_completion(user_id, quest_id)
        events = [
            e for e in await db.get_practice_events(user_id) if e.quest_id == quest_id
        ]
        results = [e for e in events if e.credit != "self_reported"]
        result_today = any(e.event_date.date() >= today for e in results)
        missed_today = any(
            e.event_date.date() == today and not e.success for e in results
        )
        claim = credit == "self_reported"
        is_new = not results and not is_earlier_solve(events, completion)
        was_solved = completion is not None and completion.success
        solved = was_solved or claim or passed

        if completion is None:
            completion = QuestCompletion(
                id=f"{user_id}_{quest_id}",
                user_id=user_id,
                quest_id=quest_id,
                pattern_id=_pattern_of(quest_id),
                completed_at=now,
                hints_used=1 if credit == "learning" else 0,
                stability_days=initial_stability_for_solve(False, 0),
                peak_stability_days=initial_stability_for_solve(False, 0),
            )
        completion.success = solved

        if claim:
            if not result_today:
                anchor = (completion.last_reviewed or completion.completed_at).date()
                completion.next_review_in = anchor_relative_interval(
                    CLAIM_REVIEW_DAYS if due_in_days is None else due_in_days,
                    anchor=anchor,
                    today=today,
                )
        elif not result_today or (missed and not missed_today):
            if is_new:
                stability = initial_stability_for_solve(not missed, int(small))
                peak, days = stability, 1
            else:
                stability, peak = update_stability(
                    completion.stability_days,
                    completion.peak_stability_days,
                    completion_retrievability(completion, today=today),
                    success=not missed,
                    hints_used=int(small),
                )
                iso = await db.get_interview_date(user_id)
                interview = date.fromisoformat(iso) if iso else None
                days = (
                    1
                    if missed
                    else days_until_target_retention(
                        stability, target_retention=retention_target(today, interview)
                    )
                )
                completion.review_count += 1
            completion.stability_days = stability
            completion.peak_stability_days = peak
            completion.last_reviewed = now
            completion.next_review_in = days if due_in_days is None else due_in_days
        await db.upsert_quest_completion(completion)

        # An app version before v11 reads `hints_used` and `assistance_tracked`.
        # These values stop it from showing this event as Cold Verified.
        await db.add_practice_event(
            user_id=user_id,
            quest_id=quest_id,
            pattern_id=completion.pattern_id,
            event_type="solve"
            if solved and not was_solved and not missed
            else "review",
            success=not missed,
            hints_used=1 if credit == "learning" else 0,
            event_date=now,
            assistance_tracked=not claim,
            was_blind=was_blind,
            recognition_recorded=recognition_recorded,
            credit=credit,
            attempt_id=attempt_id,
        )
        await db.upsert_daily_log(
            user_id=user_id,
            problems_delta=int(solved and not was_solved),
            pattern_worked=completion.pattern_id,
        )
        return completion
