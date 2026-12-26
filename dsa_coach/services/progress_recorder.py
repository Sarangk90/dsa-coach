"""Shared progress-recording logic used by both the agent tools and the dashboard.

`record_solve` and `record_review_result` are the single source of truth for what
happens when a solve or review is recorded: which tables get written, in what
order, and how derived stats/milestones are computed. The agent tools
(`complete_quest`, `record_review` in `dsa_coach/tools/`) and the dashboard
actions (`mark_solved`, `mark_reviewed` in `dsa_coach/web/actions.py`) are both
thin wrappers around this module, so they can never disagree about scheduling,
derived progress, or milestones.

See docs/superpowers/specs/2026-08-08-dashboard-progress-marking-design.md.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta

from ..constants import MASTERY_THRESHOLD
from ..curriculum import (
    DEFAULT_CURRICULUM_MODE,
    count_total_quests_for_pattern,
    find_quest,
    get_pattern_name,
    resolve_canonical_quest_id,
)
from ..domain.credit import is_earlier_solve
from ..domain.memory_decay import (
    DEFAULT_TARGET_RETENTION,
    INTERVIEW_TARGET_RETENTION,
    completion_retrievability,
    days_until_target_retention,
    human_memory_summary,
    initial_stability_for_solve,
    update_stability,
)
from ..domain.review_scheduling import anchor_relative_interval
from ..storage.db import Database
from ..storage.models import PatternProgress, QuestCompletion

CLAIM_REVIEW_DAYS = 2


@dataclass
class SolveOutcome:
    """Result of recording a first-time solve (or a rejected re-solve)."""

    quest_id: str
    title: str
    pattern_id: str
    pattern_progress: int
    already_completed: bool
    milestone_awarded: dict | None
    total_quests_completed: int
    completed_at: datetime | None = None


@dataclass
class ReviewOutcome:
    """Result of recording a spaced-repetition review."""

    quest_id: str
    pattern_id: str
    review_count: int
    next_review_in_days: int
    next_review_date: str
    stability_days: float = 2.0
    memory_summary: str = ""


def retention_target(today: date, interview: date | None) -> float:
    if interview and 1 <= (interview - today).days <= 14:
        return INTERVIEW_TARGET_RETENTION
    return DEFAULT_TARGET_RETENTION


def _pattern_of(quest_id: str) -> str:
    quest = find_quest(quest_id, "fast_track") or find_quest(quest_id, "neetcode_150")
    if quest is None:
        raise LookupError(f"Unknown quest_id: {quest_id}")
    return str(quest.get("pattern", "unknown"))


async def _refresh_pattern_cache(
    db: Database, user_id: str, pattern_id: str, now: datetime
) -> None:
    """Keep ``pattern_progress`` current for an app version before v11."""
    progress = await db.get_pattern_progress(user_id, pattern_id)
    if progress is None:
        progress = PatternProgress(
            id=f"{user_id}_{pattern_id}", user_id=user_id, pattern_id=pattern_id
        )
    total = count_total_quests_for_pattern(pattern_id) or progress.quests_total
    stats = await db.get_derived_pattern_stats(user_id, pattern_id, quests_total=total)
    progress.quests_total = total
    progress.quests_completed = int(stats["quests_completed"])
    progress.progress = int(stats["progress"])
    progress.last_practiced = now
    await db.upsert_pattern_progress(progress)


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
    changes memory. A first miss always does. A claim never does.
    """
    today = now.date()
    async with db.transaction():
        completion = await db.get_quest_completion(user_id, quest_id)
        events = [
            e for e in await db.get_practice_events(user_id) if e.quest_id == quest_id
        ]
        results = [e for e in events if e.credit != "self_reported"]
        result_today = any(e.event_date.date() == today for e in results)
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
            event_type="solve" if solved and not was_solved else "review",
            success=not missed,
            hints_used=1 if credit == "learning" else 0,
            event_date=now,
            assistance_tracked=not claim,
            was_blind=was_blind,
            recognition_recorded=recognition_recorded,
            credit=credit,
            attempt_id=attempt_id,
        )
        await _refresh_pattern_cache(db, user_id, completion.pattern_id, now)
        await db.upsert_daily_log(
            user_id=user_id,
            problems_delta=int(solved and not was_solved),
            pattern_worked=completion.pattern_id,
        )
        return completion


async def record_solve(
    db: Database,
    user_id: str,
    quest_id: str,
    *,
    success: bool = True,
    time_minutes: int | None = None,
    hints_used: int = 0,
    mode: str = DEFAULT_CURRICULUM_MODE,
) -> SolveOutcome | None:
    """Record a first-time solve of ``quest_id``.

    Returns ``None`` when ``quest_id`` doesn't resolve to any curriculum
    problem. Re-solving an already-completed quest is a no-op on every
    table; the returned outcome has ``already_completed=True`` and reflects
    the *original* completion (nothing is recalculated or overwritten).

    Writes (only on a genuinely new completion), in order:
    1. ``quest_completions`` - the completion record (source of truth),
       scheduled to review again tomorrow.
    2. ``practice_events`` - an append-only ``solve`` event (feeds the matrix).
    3. ``pattern_progress`` - refreshed from derived stats (``quests_total``
       is re-read from the live curriculum so it can't go stale).
    4. ``daily_logs`` - today's activity counters.

    A ``pattern_mastered`` milestone is awarded the moment derived progress
    crosses ``MASTERY_THRESHOLD`` (and the pattern wasn't already mastered).
    """
    quest = find_quest(quest_id, mode)
    if not quest:
        return None

    canonical_quest_id = resolve_canonical_quest_id(quest_id, mode)
    pattern_id = quest.get("pattern", "unknown")
    title = quest.get("title", canonical_quest_id)

    async with db.transaction():
        existing_completion = await db.get_quest_completion(user_id, canonical_quest_id)
        if existing_completion is not None:
            pattern_progress_record = await db.get_pattern_progress(user_id, pattern_id)
            return SolveOutcome(
                quest_id=canonical_quest_id,
                title=title,
                pattern_id=pattern_id,
                pattern_progress=(
                    pattern_progress_record.progress if pattern_progress_record else 0
                ),
                already_completed=True,
                milestone_awarded=None,
                total_quests_completed=await db.get_total_quests_completed(user_id),
                completed_at=existing_completion.completed_at,
            )

        # NEW COMPLETION - insert the quest completion record (SOURCE OF TRUTH).
        # Counters (quests_completed, progress) are DERIVED from this table.
        init_stability = initial_stability_for_solve(success, hints_used)
        completion = QuestCompletion(
            id=f"{user_id}_{canonical_quest_id}",
            user_id=user_id,
            quest_id=canonical_quest_id,
            pattern_id=pattern_id,
            completed_at=datetime.now(),
            time_minutes=time_minutes,
            hints_used=hints_used,
            success=success,
            last_reviewed=datetime.now(),
            next_review_in=1,  # 24h consolidation review tomorrow
            stability_days=init_stability,
            peak_stability_days=init_stability,
        )
        await db.upsert_quest_completion(completion)

        # Append-only practice event (matrix history + honest assistance tracking).
        await db.add_practice_event(
            user_id=user_id,
            quest_id=canonical_quest_id,
            pattern_id=pattern_id,
            event_type="solve",
            success=success,
            time_minutes=time_minutes,
            hints_used=hints_used,
            assistance_tracked=True,
        )

        # Always prefer the live curriculum total so a grown curriculum refreshes
        # the denominator (prevents stale quests_total drift). Fall back to any
        # stored value only when the pattern isn't in the curriculum.
        pattern_progress = await db.get_pattern_progress(user_id, pattern_id)
        curriculum_total = count_total_quests_for_pattern(pattern_id, mode)
        if curriculum_total > 0:
            quests_total = curriculum_total
        elif pattern_progress and pattern_progress.quests_total > 0:
            quests_total = pattern_progress.quests_total
        else:
            quests_total = 0

        # Get derived stats from quest_completions (single source of truth). Pass
        # quests_total for proper progress scaling.
        derived_stats = await db.get_derived_pattern_stats(
            user_id, pattern_id, quests_total=quests_total
        )
        derived_progress = int(derived_stats["progress"])
        derived_quests_completed = int(derived_stats["quests_completed"])

        # Update pattern_progress for non-derived fields (last_practiced, mastered,
        # quests_total).
        if not pattern_progress:
            pattern_progress = PatternProgress(
                id=f"{user_id}_{pattern_id}",
                user_id=user_id,
                pattern_id=pattern_id,
                quests_total=quests_total,
            )

        # Refresh the denominator from the curriculum so it can't go stale.
        if quests_total > 0:
            pattern_progress.quests_total = quests_total

        pattern_progress.last_practiced = datetime.now()
        # Sync derived values into pattern_progress for fast reads.
        pattern_progress.quests_completed = derived_quests_completed
        pattern_progress.progress = derived_progress

        await db.upsert_pattern_progress(pattern_progress)

        # Always logged, regardless of pattern/mastery outcome.
        await db.upsert_daily_log(
            user_id=user_id,
            problems_delta=1,
            time_delta_mins=time_minutes or 0,
            hints_delta=hints_used,
            pattern_worked=pattern_id,
        )

        milestone_awarded = None
        if derived_progress >= MASTERY_THRESHOLD and not pattern_progress.mastered:
            pattern_progress.mastered = True
            await db.upsert_pattern_progress(pattern_progress)

            pattern_name = get_pattern_name(pattern_id)
            milestone_id = await db.add_milestone(
                user_id=user_id,
                milestone_type="pattern_mastered",
                description=f"Mastered {pattern_name}!",
                pattern_id=pattern_id,
            )
            milestone_awarded = {
                "type": "pattern_mastered",
                "id": milestone_id,
                "description": f"Mastered {pattern_name}!",
            }

        total_quests_completed = await db.get_total_quests_completed(user_id)

        return SolveOutcome(
            quest_id=canonical_quest_id,
            title=title,
            pattern_id=pattern_id,
            pattern_progress=derived_progress,
            already_completed=False,
            milestone_awarded=milestone_awarded,
            total_quests_completed=total_quests_completed,
            completed_at=completion.completed_at,
        )


async def record_review_result(
    db: Database,
    user_id: str,
    quest_id: str,
    *,
    success: bool = True,
    hints_used: int = 0,
    next_review_in_days: int | None = None,
    was_blind: bool | None = None,
    recognition_recorded: bool = False,
) -> ReviewOutcome | None:
    """Record a spaced-repetition review of ``quest_id``.

    Returns ``None`` when the quest has no completion record to review (it
    was never solved, or the id doesn't resolve).

    By default the next review date is computed from the interview-aware
    cadence (``next_review_interval``); pass ``next_review_in_days`` to
    override it explicitly - this wins even on a failed review, which would
    otherwise force a 1-day interval.

    Callers are responsible for validating ``next_review_in_days`` (e.g.
    rejecting negative values) before calling this - the service assumes a
    caller-validated input.
    """
    canonical_quest_id = resolve_canonical_quest_id(quest_id)

    async with db.transaction():
        completion = await db.get_quest_completion(user_id, canonical_quest_id)
        if not completion:
            return None

        today = datetime.now().date()
        current_r = completion_retrievability(completion, today=today)
        new_stability, new_peak = update_stability(
            completion.stability_days,
            completion.peak_stability_days,
            current_r,
            success=success,
            hints_used=hints_used,
        )

        completion.review_count += 1
        completion.last_reviewed = datetime.now()
        completion.stability_days = new_stability
        completion.peak_stability_days = new_peak

        if next_review_in_days is not None:
            # Explicit request wins over the automatic cadence - even on a failed
            # review, where the cadence would otherwise force 1 day.
            completion.next_review_in = next_review_in_days
        elif not success:
            completion.next_review_in = 1
        else:
            iso = await db.get_interview_date(user_id)
            target_r = retention_target(today, date.fromisoformat(iso) if iso else None)
            completion.next_review_in = days_until_target_retention(
                new_stability, target_retention=target_r
            )

        await db.upsert_quest_completion(completion)

        # Append-only practice event (matrix history + honest assistance tracking).
        await db.add_practice_event(
            user_id=user_id,
            quest_id=canonical_quest_id,
            pattern_id=completion.pattern_id,
            event_type="review",
            was_blind=was_blind,
            recognition_recorded=recognition_recorded,
            success=success,
            hints_used=hints_used,
            assistance_tracked=True,
        )

        pattern_progress = await db.get_pattern_progress(user_id, completion.pattern_id)
        curriculum_total = count_total_quests_for_pattern(completion.pattern_id)
        quests_total = (
            curriculum_total
            if curriculum_total > 0
            else (pattern_progress.quests_total if pattern_progress else 0)
        )

        derived_stats = await db.get_derived_pattern_stats(
            user_id, completion.pattern_id, quests_total=quests_total
        )

        if not pattern_progress:
            pattern_progress = PatternProgress(
                id=f"{user_id}_{completion.pattern_id}",
                user_id=user_id,
                pattern_id=completion.pattern_id,
                quests_total=quests_total,
            )

        if quests_total > 0:
            pattern_progress.quests_total = quests_total

        pattern_progress.last_practiced = datetime.now()
        pattern_progress.quests_completed = int(derived_stats["quests_completed"])
        pattern_progress.progress = int(derived_stats["progress"])
        if derived_stats["mastered"] and not pattern_progress.mastered:
            # Unlike record_solve, reviews flip the mastered flag but never award
            # a milestone. Preserved intentionally - see the design doc.
            pattern_progress.mastered = True

        await db.upsert_pattern_progress(pattern_progress)

        next_review_date = datetime.now() + timedelta(days=completion.next_review_in)

        return ReviewOutcome(
            quest_id=canonical_quest_id,
            pattern_id=completion.pattern_id,
            review_count=completion.review_count,
            next_review_in_days=completion.next_review_in,
            next_review_date=next_review_date.date().isoformat(),
            stability_days=completion.stability_days,
            memory_summary=human_memory_summary(1.0, completion.stability_days)
            if success
            else "Needs another review",
        )
