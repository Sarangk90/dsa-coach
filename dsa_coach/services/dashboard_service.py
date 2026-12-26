"""Async dashboard, schedule, pattern roadmap, and practice matrix service.

Operates directly on async ``Database`` (zero ``SyncDatabase`` overhead),
classifies mastery honestly across 3 completed states (``cold_verified``,
``assisted``, ``legacy``), caps daily reviews to prevent debt spirals, and
produces the 4-stage Pattern Mastery Ladder for the unified browser UI.
"""

from __future__ import annotations

import contextlib
from collections import defaultdict
from datetime import date, datetime, timedelta
from typing import Any

from dsa_coach.ai.client import PREFERRED_PROVIDER, check_ai_available
from dsa_coach.curriculum import get_curriculum_data, load_all_problems
from dsa_coach.domain.mastery import (
    classify_problem_mastery,
    compute_pattern_mastery,
)
from dsa_coach.domain.memory_decay import (
    classify_memory_state,
    compute_retrievability,
    current_recall,
    human_memory_summary,
)
from dsa_coach.domain.readiness import (
    classify_review_urgency,
    compute_decay_readiness,
    review_due_date,
)
from dsa_coach.storage.db import Database
from dsa_coach.storage.models import (
    ConceptUnderstanding,
    PatternTakeaway,
    PracticeEvent,
    QuestCompletion,
)

DEFAULT_DAILY_REVIEW_CAP = 3
_MAX_CONCEPT_NOTES = 6


def classify_mastery_status(
    completion: QuestCompletion | None,
    events: list[PracticeEvent],
    today: date | None = None,
) -> str:
    """Honestly classify a problem's mastery state from tracked evidence.

    Returns one of: ``"not_started"``, ``"interview_proof"``, ``"cold_verified"``,
    ``"assisted"``, ``"legacy"``.
    """
    return classify_problem_mastery(completion, events, today=today)


def _memory_fields(recall: float | None, stability_days: float) -> dict[str, Any]:
    """Return the memory fields of a problem. A claim alone has no memory."""
    if recall is None:
        return {
            "retrievability": None,
            "memory_state": "unseen",
            "memory_summary": "Not checked yet",
        }
    return {
        "retrievability": round(recall, 3),
        "memory_state": classify_memory_state(recall),
        "memory_summary": human_memory_summary(recall, stability_days),
    }


def _normalize_source(source: str | None) -> str | None:
    if source in (None, "", "all", "All"):
        return None
    if source in ("fast_track", "Fast Track"):
        return "fast_track"
    if source in ("neetcode_150", "NeetCode 150"):
        return "neetcode_150"
    return "fast_track"


def _compute_streak_days(events: list[PracticeEvent], today: date) -> int:
    active_dates = {e.event_date.date() for e in events}
    if not active_dates:
        return 0
    cursor = today if today in active_dates else today - timedelta(days=1)
    if cursor not in active_dates:
        return 0
    streak = 0
    while cursor in active_dates:
        streak += 1
        cursor -= timedelta(days=1)
    return streak


def _pattern_metadata_map(source: str | None) -> dict[str, dict[str, Any]]:
    """Return pattern metadata (name, description, concepts) from quests.json."""
    data = get_curriculum_data()
    modes = [source] if source else ["fast_track", "neetcode_150"]
    out: dict[str, dict[str, Any]] = {}
    for mode in modes:
        for pat in data.get("curriculum", {}).get(mode, []):
            pid = pat.get("pattern_id", "")
            if not pid or pid in out:
                continue
            concepts = [
                {
                    "concept_id": c.get("concept_id", ""),
                    "concept_name": c.get("concept_name", ""),
                    "key_insight": c.get("key_insight", ""),
                }
                for c in pat.get("concepts", [])
            ]
            out[pid] = {
                "pattern_id": pid,
                "pattern_name": pat.get("pattern_name")
                or pid.replace("_", " ").title(),
                "description": pat.get("description", ""),
                "core_template": pat.get("core_template", ""),
                "concepts": concepts,
            }
    return out


def _build_due_review_items(
    problems: list[dict[str, Any]],
    completions: dict[str, QuestCompletion],
    events_by_quest: dict[str, list[PracticeEvent]],
    today: date,
) -> list[dict[str, Any]]:
    """Build prioritized due/overdue review items."""
    due_items: list[dict[str, Any]] = []
    for p in problems:
        qid = p["problem_id"]
        comp = completions.get(qid)
        if not comp:
            continue
        due = review_due_date(
            comp.completed_at, comp.last_reviewed, comp.next_review_in
        )
        if any(ev.event_date.date() == today for ev in events_by_quest.get(qid, [])):
            continue
        urgency = classify_review_urgency(due, today)
        if urgency not in ("overdue", "due_today"):
            continue
        q_events = events_by_quest.get(qid, [])
        last_failed = bool(q_events and not q_events[-1].success)
        days_overdue = max(0, (today - due).days)
        due_items.append(
            {
                "quest_id": qid,
                "title": p["problem_name"],
                "pattern_id": p["pattern_id"],
                "pattern_name": p["pattern_name"],
                "difficulty": p["difficulty"],
                "slice": p["slice"],
                "leetcode_url": p["leetcode_url"],
                "due_date": due.isoformat(),
                "urgency": urgency,
                "days_overdue": days_overdue,
                "review_count": comp.review_count,
                "last_failed": last_failed,
                "mastery_state": classify_mastery_status(comp, q_events, today),
                "stability_days": round(comp.stability_days, 1),
                **_memory_fields(
                    current_recall(comp, q_events, today), comp.stability_days
                ),
                "deferred": False,
            }
        )

    # Priority: failed last time > Slice 1 > most overdue > fewest reviews
    due_items.sort(
        key=lambda item: (
            0 if item["last_failed"] else 1,
            item["slice"] if item["slice"] > 0 else 9,
            -item["days_overdue"],
            item["review_count"],
            item["title"],
        )
    )
    return due_items


def _build_mastery_ladder(
    *,
    concepts_understood: int,
    concepts_total: int,
    solved_count: int,
    total_problems: int,
    cold_verified_count: int,
    overdue_count: int,
    mastered: bool,
) -> dict[str, Any]:
    """Compute the 4-stage Pattern Mastery Ladder."""
    stage1_done = concepts_understood > 0 or solved_count > 0
    stage2_done = solved_count >= max(1, min(2, total_problems))
    stage3_done = cold_verified_count >= max(1, min(2, total_problems))
    stage4_done = mastered and overdue_count == 0 and cold_verified_count > 0

    current_stage = 1
    if stage1_done:
        current_stage = 2
    if stage2_done:
        current_stage = 3
    if stage3_done:
        current_stage = 4

    stages = [
        {
            "stage": 1,
            "key": "understand",
            "label": "Understand",
            "detail": (
                f"{concepts_understood}/{concepts_total} concepts"
                if concepts_total
                else "Core intuition"
            ),
            "completed": stage1_done,
        },
        {
            "stage": 2,
            "key": "guided",
            "label": "Guided",
            "detail": f"{solved_count}/{total_problems} solved",
            "completed": stage2_done,
        },
        {
            "stage": 3,
            "key": "independent",
            "label": "Independent",
            "detail": f"{cold_verified_count} cold verified",
            "completed": stage3_done,
        },
        {
            "stage": 4,
            "key": "cold_mastery",
            "label": "Cold Mastery",
            "detail": (
                "Ready"
                if stage4_done
                else (f"{overdue_count} overdue" if overdue_count else "In progress")
            ),
            "completed": stage4_done,
        },
    ]
    return {"current_stage": current_stage, "stages": stages}


def _build_smart_review_plan(
    *,
    problems: list[dict[str, Any]],
    completions: dict[str, QuestCompletion],
    due_items: list[dict[str, Any]],
    events: list[PracticeEvent],
    today: date,
    max_items: int = 3,
) -> dict[str, Any]:
    """Select today's highest-leverage review batch using blocked-vs-interleaved science.

    1. Yesterday / recent consolidation (1-3d ago) -> protect fragile new memories first.
    2. Rusty patterns (R < 60%) -> blocked by a single pattern so the brain reloads
       one mental model cleanly instead of thrashing across unrelated patterns.
    3. Solid / fading (R >= 60%) -> interleaved across distinct patterns for true
       blind cold recognition.
    """
    due_by_id = {item["quest_id"]: item for item in due_items}

    # 1. Recent consolidation (touched 1-3 days ago, not yet touched today)
    recent_ids: list[tuple[int, int, str]] = []
    seen_recent: set[str] = set()
    for ev in reversed(events):
        qid = ev.quest_id
        if qid in seen_recent or qid not in due_by_id:
            continue
        seen_recent.add(qid)
        days_ago = (today - ev.event_date.date()).days
        if 1 <= days_ago <= 3:
            comp = completions[qid]
            # Prefer fragile recent items (failed or used hints or low review count)
            fragility = (
                0
                if (not ev.success or ev.hints_used > 0)
                else 1 + min(comp.review_count, 5)
            )
            recent_ids.append((days_ago, fragility, qid))

    if recent_ids:
        recent_ids.sort(key=lambda t: (t[0], t[1], t[2]))
        chosen: list[dict[str, Any]] = []
        min_days_ago = recent_ids[0][0]
        chosen = [due_by_id[qid] for _, _, qid in recent_ids[:max_items]]
        time_phrase = "yesterday" if min_days_ago == 1 else f"{min_days_ago} days ago"
        return {
            "mode": "yesterday",
            "time_phrase": time_phrase,
            "pattern_id": None,
            "pattern_name": None,
            "items": chosen,
        }

    # 2. Rusty pattern-grouped rescue (blocked by pattern when R < 60%)
    rusty_by_pattern: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for item in due_items:
        if item.get("memory_state") == "rusty":
            rusty_by_pattern[item["pattern_id"]].append(item)

    if rusty_by_pattern:
        # Prefer Slice 1 patterns with >=2 rusty items so a single pattern reloads cleanly.
        def _pat_rank(
            entry: tuple[str, list[dict[str, Any]]],
        ) -> tuple[int, int, float]:
            _, items = entry
            best_slice = min((it["slice"] if it["slice"] > 0 else 9) for it in items)
            has_group = 0 if len(items) >= 2 else 1
            avg_r = sum(it.get("retrievability", 0.5) for it in items) / len(items)
            return (best_slice, has_group, avg_r)

        best_pid, best_items = min(rusty_by_pattern.items(), key=_pat_rank)
        # Mix easiest-first within the rusty pattern for a quick confidence rebound
        diff_rank = {"easy": 0, "medium": 1, "hard": 2}
        best_items_sorted = sorted(
            best_items,
            key=lambda it: (
                diff_rank.get(str(it.get("difficulty", "")).lower(), 1),
                it.get("retrievability", 0.5),
            ),
        )
        return {
            "mode": "rusty_pattern",
            "time_phrase": None,
            "pattern_id": best_pid,
            "pattern_name": best_items_sorted[0]["pattern_name"],
            "items": best_items_sorted[:max_items],
        }

    # 3. Solid / fading interleaved blind recall (distinct patterns!)
    if due_items:
        interleaved: list[dict[str, Any]] = []
        used_patterns: set[str] = set()
        for item in due_items:
            if item["pattern_id"] not in used_patterns:
                interleaved.append(item)
                used_patterns.add(item["pattern_id"])
                if len(interleaved) >= max_items:
                    break
        if len(interleaved) < max_items:
            picked_ids = {i["quest_id"] for i in interleaved}
            for item in due_items:
                if item["quest_id"] not in picked_ids:
                    interleaved.append(item)
                    if len(interleaved) >= max_items:
                        break
        return {
            "mode": "fading_interleaved",
            "time_phrase": None,
            "pattern_id": None,
            "pattern_name": None,
            "items": interleaved,
        }

    return {
        "mode": "fresh_ahead",
        "time_phrase": None,
        "pattern_id": None,
        "pattern_name": None,
        "items": [],
    }


async def get_dashboard_summary(
    db: Database,
    user_id: str = "default",
    source: str | None = "fast_track",
    daily_cap: int = DEFAULT_DAILY_REVIEW_CAP,
) -> dict[str, Any]:
    """Return high-signal stats, capped daily review batch, and next recommendation."""
    norm_source = _normalize_source(source)
    problems = load_all_problems(norm_source)
    visible_ids = {p["problem_id"] for p in problems}

    profile = await db.get_profile_or_default(user_id)
    completions_list = await db.get_completed_quests(user_id)
    events = [
        ev for ev in await db.get_practice_events(user_id) if ev.quest_id in visible_ids
    ]

    completions = {c.quest_id: c for c in completions_list if c.quest_id in visible_ids}
    events_by_quest: dict[str, list[PracticeEvent]] = defaultdict(list)
    for ev in events:
        if ev.quest_id in visible_ids:
            events_by_quest[ev.quest_id].append(ev)

    today = date.today()
    due_items = _build_due_review_items(problems, completions, events_by_quest, today)

    interview_proof_count = 0
    cold_count = 0
    assisted_count = 0
    legacy_count = 0
    fresh_count = 0
    fading_count = 0
    rusty_count = 0
    retrievabilities: list[float] = []
    stabilities: list[float] = []

    for qid, comp in completions.items():
        state = classify_mastery_status(comp, events_by_quest.get(qid, []), today)
        if state == "interview_proof":
            interview_proof_count += 1
            cold_count += 1
        elif state == "cold_verified":
            cold_count += 1
        elif state == "assisted":
            assisted_count += 1
        elif state == "legacy":
            legacy_count += 1

        r_val = current_recall(comp, events_by_quest.get(qid, []), today)
        if r_val is None:
            continue
        retrievabilities.append(r_val)
        stabilities.append(comp.stability_days)
        m_state = classify_memory_state(r_val)
        if m_state == "fresh":
            fresh_count += 1
        elif m_state == "fading":
            fading_count += 1
        else:
            rusty_count += 1

    interview_date = profile.interview_date
    days_to_interview: int | None = None
    if interview_date:
        try:
            days_to_interview = (date.fromisoformat(interview_date) - today).days
        except ValueError:
            days_to_interview = None

    total_problems = len(problems)
    completed_count = len(completions)
    overall_pct = (
        round((completed_count / total_problems) * 100) if total_problems else 0
    )
    overdue_count = sum(1 for item in due_items if item["urgency"] == "overdue")
    readiness_score = compute_decay_readiness(total_problems, retrievabilities)
    avg_stability_days = (
        round(sum(stabilities) / len(stabilities), 1) if stabilities else 0.0
    )
    week_ago = today - timedelta(days=6)
    weekly_reps = sum(1 for e in events if week_ago <= e.event_date.date() <= today)
    tracked_reviews = [
        e
        for e in events
        if week_ago <= e.event_date.date() <= today
        and e.event_type == "review"
        and e.assistance_tracked
        and e.was_blind
    ]
    cold_recall_rate = (
        round(
            100
            * sum(1 for e in tracked_reviews if e.success and e.hints_used == 0)
            / len(tracked_reviews)
        )
        if tracked_reviews
        else None
    )
    last_active_date = max((e.event_date.date() for e in events), default=None)
    days_since_last_practice = (
        (today - last_active_date).days if last_active_date is not None else None
    )

    # Build adaptive smart review plan (blocked by pattern when rusty, interleaved when solid).
    smart_review_plan = _build_smart_review_plan(
        problems=problems,
        completions=completions,
        due_items=due_items,
        events=events,
        today=today,
        max_items=min(3, daily_cap),
    )

    closed = profile.warmup_closed_date == today.isoformat()
    today_batch = [] if closed else smart_review_plan["items"]
    # Explicit larger caps remain supported for existing reporting clients.
    if daily_cap > 3 and not closed:
        today_batch.extend(
            [r for r in due_items if r not in today_batch][
                : daily_cap - len(today_batch)
            ]
        )
    smart_review_plan["items"] = today_batch
    overflow = [r for r in due_items if r not in today_batch]
    # Recommend next problem: first due review, else first unsolved Slice 1 problem.
    next_up: dict[str, Any] | None = None
    if today_batch:
        first = today_batch[0]
        next_up = {
            "kind": "review",
            "quest_id": first["quest_id"],
            "title": first["title"],
            "pattern_id": first["pattern_id"],
            "pattern_name": first["pattern_name"],
            "reason": (
                f"Overdue by {first['days_overdue']}d"
                if first["days_overdue"] > 0
                else "Due for cold recall today"
            ),
            "blind_recommended": True,
        }
    else:
        unsolved = [p for p in problems if p["problem_id"] not in completions]
        unsolved.sort(
            key=lambda p: (p["slice"] if p["slice"] > 0 else 9, p["problem_name"])
        )
        if unsolved:
            nxt = unsolved[0]
            next_up = {
                "kind": "practice",
                "quest_id": nxt["problem_id"],
                "title": nxt["problem_name"],
                "pattern_id": nxt["pattern_id"],
                "pattern_name": nxt["pattern_name"],
                "reason": (
                    f"Slice {nxt['slice']} core problem"
                    if nxt["slice"]
                    else "Next problem in curriculum"
                ),
                "blind_recommended": False,
            }

    ai_ok, ai_msg = check_ai_available()
    return {
        "source": norm_source or "all",
        "profile": {
            "name": profile.name,
            "interview_date": interview_date,
            "days_to_interview": days_to_interview,
        },
        "stats": {
            "completed": completed_count,
            "total_problems": total_problems,
            "overall_progress": overall_pct,
            "readiness_score": readiness_score,
            "avg_stability_days": avg_stability_days,
            "weekly_reps": weekly_reps,
            "cold_recall_rate": cold_recall_rate,
            "memory_health": {
                "fresh": fresh_count,
                "fading": fading_count,
                "rusty": rusty_count,
            },
            "streak_days": _compute_streak_days(events, today),
            "days_since_last_practice": days_since_last_practice,
            "interview_proof_count": interview_proof_count,
            "cold_verified_count": cold_count,
            "assisted_count": assisted_count,
            "legacy_count": legacy_count,
            "due_reviews_count": len(due_items),
            "overdue_count": overdue_count,
        },
        "review_batch": {
            "cap": daily_cap,
            "today": today_batch,
            "overflow_count": len(overflow),
            "all_due_count": len(due_items),
        },
        "smart_review_plan": smart_review_plan,
        "warmup_closed": closed,
        "extra_review": overflow[0] if overflow else None,
        "next_up": next_up,
        "ai": {
            "available": ai_ok,
            "provider": PREFERRED_PROVIDER,
            "message": ai_msg,
        },
    }


async def get_upcoming_schedule(
    db: Database,
    user_id: str = "default",
    source: str | None = "fast_track",
    days: int = 7,
    daily_cap: int = DEFAULT_DAILY_REVIEW_CAP,
) -> dict[str, Any]:
    """Build a capped 7-day spaced-repetition schedule with overflow spillover."""
    norm_source = _normalize_source(source)
    problems = load_all_problems(norm_source)
    problem_by_id = {p["problem_id"]: p for p in problems}

    completions_list = await db.get_completed_quests(user_id)
    events = await db.get_practice_events(user_id)
    completions = {
        c.quest_id: c for c in completions_list if c.quest_id in problem_by_id
    }
    events_by_quest: dict[str, list[PracticeEvent]] = defaultdict(list)
    for ev in events:
        if ev.quest_id in problem_by_id:
            events_by_quest[ev.quest_id].append(ev)

    today = date.today()
    day_dates = [today + timedelta(days=i) for i in range(days)]
    day_buckets: dict[date, list[dict[str, Any]]] = {d: [] for d in day_dates}

    # 1. Due & overdue items prioritized into today up to daily_cap; remainder spills forward.
    due_items = _build_due_review_items(problems, completions, events_by_quest, today)
    summary = await get_dashboard_summary(db, user_id, source, daily_cap=daily_cap)
    day_buckets[today] = summary["review_batch"]["today"]
    assigned = {r["quest_id"] for r in day_buckets[today]}
    overflow = [
        dict(item, deferred=True)
        for item in due_items
        if item["quest_id"] not in assigned
    ]

    # 2. Naturally scheduled future reviews in the window.
    future_by_day: dict[date, list[dict[str, Any]]] = defaultdict(list)
    for qid, comp in completions.items():
        due = review_due_date(
            comp.completed_at, comp.last_reviewed, comp.next_review_in
        )
        if today < due <= day_dates[-1]:
            p = problem_by_id[qid]
            future_by_day[due].append(
                {
                    "quest_id": qid,
                    "title": p["problem_name"],
                    "pattern_id": p["pattern_id"],
                    "pattern_name": p["pattern_name"],
                    "difficulty": p["difficulty"],
                    "slice": p["slice"],
                    "leetcode_url": p["leetcode_url"],
                    "due_date": due.isoformat(),
                    "urgency": "upcoming",
                    "days_overdue": 0,
                    "review_count": comp.review_count,
                    "last_failed": False,
                    "mastery_state": classify_mastery_status(
                        comp, events_by_quest.get(qid, [])
                    ),
                    "deferred": False,
                }
            )

    pending = overflow.copy()
    for d in day_dates[1:]:
        candidates = future_by_day[d] + pending
        day_buckets[d] = candidates[:daily_cap]
        pending = [dict(item, deferred=True) for item in candidates[daily_cap:]]

    schedule_days = [
        {
            "date": d.isoformat(),
            "is_today": d == today,
            "items": day_buckets[d],
        }
        for d in day_dates
    ]

    return {
        "source": norm_source or "all",
        "daily_cap": daily_cap,
        "overflow_count": len(overflow),
        "unplaced_overflow_count": len(pending),
        "days": schedule_days,
    }


async def get_pattern_roadmaps(
    db: Database,
    user_id: str = "default",
    source: str | None = "fast_track",
) -> list[dict[str, Any]]:
    """Return full 4-stage Mastery Ladder roadmaps for all patterns in ``source``."""
    norm_source = _normalize_source(source)
    problems = load_all_problems(norm_source)
    pat_meta = _pattern_metadata_map(norm_source)

    completions_list = await db.get_completed_quests(user_id)
    events = await db.get_practice_events(user_id)
    pattern_progress_list = await db.get_all_pattern_progress(user_id)
    all_mistakes = await db.get_all_mistakes(user_id)
    all_concepts = await db.get_all_concepts(user_id)
    all_takeaways = await db.get_pattern_takeaways(user_id)
    recognition_stats = await db.get_pattern_recognition_stats(user_id)

    completions = {c.quest_id: c for c in completions_list}
    progress_by_pattern = {p.pattern_id: p for p in pattern_progress_list}
    events_by_quest: dict[str, list[PracticeEvent]] = defaultdict(list)
    for ev in events:
        events_by_quest[ev.quest_id].append(ev)

    mistakes_by_pattern: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for m in all_mistakes:
        mistakes_by_pattern[m["pattern_id"]].append(m)

    concepts_by_pattern: dict[str, list[ConceptUnderstanding]] = defaultdict(list)
    for c in all_concepts:
        concepts_by_pattern[c.pattern_id].append(c)

    takeaways_by_pattern: dict[str, list[PatternTakeaway]] = defaultdict(list)
    for t in all_takeaways:
        takeaways_by_pattern[t.pattern_id].append(t)

    problems_by_pattern: dict[str, list[dict[str, Any]]] = defaultdict(list)
    pattern_order: list[str] = []
    for p in problems:
        pid = p["pattern_id"]
        if pid not in problems_by_pattern:
            pattern_order.append(pid)
        problems_by_pattern[pid].append(p)

    today = date.today()
    roadmaps: list[dict[str, Any]] = []
    for pid in pattern_order:
        p_rows = problems_by_pattern[pid]
        meta = pat_meta.get(pid, {})
        pp = progress_by_pattern.get(pid)

        solved_count = 0
        interview_proof_count = 0
        cold_count = 0
        assisted_count = 0
        legacy_count = 0
        overdue_count = 0
        due_today_count = 0
        blind_passes = 0
        blind_attempts = 0
        pattern_retrievabilities: list[float] = []
        pattern_stabilities: list[float] = []
        problem_states: list[str] = []
        formatted_problems: list[dict[str, Any]] = []

        rec_stat = recognition_stats.get(pid)
        if rec_stat is not None:
            blind_attempts += rec_stat.attempts
            blind_passes += rec_stat.passes

        for p in p_rows:
            qid = p["problem_id"]
            comp = completions.get(qid)
            q_events = events_by_quest.get(qid, [])
            mastery_state = classify_mastery_status(comp, q_events, today)
            problem_states.append(mastery_state)

            for ev in q_events:
                if (
                    ev.assistance_tracked
                    and ev.event_type == "review"
                    and ev.was_blind
                    and not ev.recognition_recorded
                ):
                    blind_attempts += 1
                    if ev.success and ev.hints_used == 0:
                        blind_passes += 1

            next_review_date_str: str | None = None
            urgency = "todo"
            memory: dict[str, Any] = {
                "retrievability": None,
                "memory_state": "unseen",
                "memory_summary": None,
            }
            if comp:
                solved_count += 1
                recall = current_recall(comp, q_events, today)
                memory = _memory_fields(recall, comp.stability_days)
                pattern_retrievabilities.append(recall or 0.0)
                pattern_stabilities.append(comp.stability_days)
                if mastery_state == "interview_proof":
                    interview_proof_count += 1
                    cold_count += 1
                elif mastery_state == "cold_verified":
                    cold_count += 1
                elif mastery_state == "assisted":
                    assisted_count += 1
                elif mastery_state == "legacy":
                    legacy_count += 1

                due = review_due_date(
                    comp.completed_at, comp.last_reviewed, comp.next_review_in
                )
                urgency = classify_review_urgency(due, today)
                next_review_date_str = due.isoformat()
                if urgency == "overdue":
                    overdue_count += 1
                elif urgency == "due_today":
                    due_today_count += 1

            formatted_problems.append(
                {
                    "problem_id": qid,
                    "title": p["problem_name"],
                    "difficulty": p["difficulty"],
                    "slice": p["slice"],
                    "leetcode_url": p["leetcode_url"],
                    "mastery_state": mastery_state,
                    "stability_days": round(comp.stability_days, 1) if comp else None,
                    **memory,
                    "urgency": urgency,
                    "next_review_date": next_review_date_str,
                    "review_count": comp.review_count if comp else 0,
                    "hints_used": comp.hints_used if comp else 0,
                    "last_practiced": (
                        (comp.last_reviewed or comp.completed_at).date().isoformat()
                        if comp
                        else None
                    ),
                }
            )

        total = len(p_rows)
        stored_concepts = concepts_by_pattern.get(pid, [])
        understood_count = sum(1 for c in stored_concepts if c.understood)
        curriculum_concepts = meta.get("concepts", [])
        concepts_total = max(len(curriculum_concepts), len(stored_concepts))
        recurring_mistakes = sum(
            1
            for m in mistakes_by_pattern.get(pid, [])
            if m.get("recurrence_count", 1) >= 2
        )

        avg_r = (
            sum(pattern_retrievabilities) / len(pattern_retrievabilities)
            if pattern_retrievabilities
            else None
        )
        avg_s = (
            round(sum(pattern_stabilities) / len(pattern_stabilities), 1)
            if pattern_stabilities
            else 0.0
        )
        pat_memory_state = (
            classify_memory_state(avg_r) if avg_r is not None else "unseen"
        )
        pat_memory_summary = (
            human_memory_summary(avg_r, avg_s) if avg_r is not None else "Not started"
        )
        rec_state = "untested"
        if rec_stat is not None and rec_stat.last_tested is not None:
            rec_elapsed = max(0, (today - rec_stat.last_tested.date()).days)
            rec_r = compute_retrievability(float(rec_elapsed), rec_stat.stability_days)
            rec_state = classify_memory_state(rec_r)

        mastery_breakdown = compute_pattern_mastery(
            total_problems=total,
            problem_states=problem_states,
            overdue_count=overdue_count,
            concepts_understood=understood_count,
            concepts_total=concepts_total,
            recurring_mistakes=recurring_mistakes,
            blind_passes=blind_passes,
            blind_attempts=blind_attempts,
            avg_retrievability=avg_r,
        )
        progress_score = (
            mastery_breakdown.overall if solved_count > 0 or pp is None else pp.progress
        )
        mastered = mastery_breakdown.tier == "interview_proof"

        ladder = _build_mastery_ladder(
            concepts_understood=understood_count,
            concepts_total=concepts_total,
            solved_count=solved_count,
            total_problems=total,
            cold_verified_count=cold_count,
            overdue_count=overdue_count,
            mastered=mastered,
        )

        roadmaps.append(
            {
                "pattern_id": pid,
                "pattern_name": meta.get("pattern_name")
                or pid.replace("_", " ").title(),
                "description": meta.get("description", ""),
                "progress": progress_score,
                "solved": solved_count,
                "total": total,
                "interview_proof": interview_proof_count,
                "cold_verified": cold_count,
                "assisted": assisted_count,
                "legacy": legacy_count,
                "overdue_count": overdue_count,
                "due_today_count": due_today_count,
                "mastered": mastered,
                "memory_state": pat_memory_state,
                "avg_retrievability": round(avg_r, 3) if avg_r is not None else None,
                "avg_stability_days": avg_s,
                "memory_summary": pat_memory_summary,
                "recognition_state": rec_state,
                "mastery_breakdown": mastery_breakdown.to_dict(),
                "ladder": ladder,
                "concepts": [
                    {
                        "concept": c.concept,
                        "understood": c.understood,
                        "notes": c.notes,
                    }
                    for c in stored_concepts
                ],
                "mistakes": [
                    {
                        "id": m["id"],
                        "quest_id": m["quest_id"],
                        "mistake_type": m["mistake_type"],
                        "description": m["description"],
                        "lesson_learned": m.get("lesson_learned"),
                        "recurrence_count": m["recurrence_count"],
                    }
                    for m in mistakes_by_pattern.get(pid, [])[:8]
                ],
                "takeaways": [
                    {
                        "id": t.id,
                        "takeaway": t.takeaway,
                        "pitfall": t.pitfall,
                        "session_id": t.session_id,
                        "created_at": t.created_at.isoformat(),
                    }
                    for t in takeaways_by_pattern.get(pid, [])
                ],
                "problems": formatted_problems,
            }
        )

    return roadmaps


async def get_pattern_roadmap(
    db: Database,
    user_id: str,
    pattern_id: str,
    source: str | None = "fast_track",
) -> dict[str, Any] | None:
    """Return a single pattern's roadmap, or None if not found."""
    roadmaps = await get_pattern_roadmaps(db, user_id=user_id, source=source)
    for rm in roadmaps:
        if rm["pattern_id"] == pattern_id:
            return rm
    if source is not None:
        all_roadmaps = await get_pattern_roadmaps(db, user_id=user_id, source=None)
        for rm in all_roadmaps:
            if rm["pattern_id"] == pattern_id:
                return rm
    return None


async def get_practice_matrix_async(
    db: Database,
    user_id: str = "default",
    source: str | None = "fast_track",
    window_days: int = 21,
    future_days: int | None = None,
) -> dict[str, Any]:
    """Async practice matrix builder for the browser Progress -> Matrix view."""
    norm_source = _normalize_source(source)
    problems = load_all_problems(norm_source)
    visible_ids = {p["problem_id"] for p in problems}

    events = await db.get_practice_events(user_id)
    completions_list = await db.get_completed_quests(user_id)
    all_mistakes = await db.get_all_mistakes(user_id)
    all_concepts = await db.get_all_concepts(user_id)
    interview_date = await db.get_interview_date(user_id)

    completions = {c.quest_id: c for c in completions_list}
    events_by_quest: dict[str, list[PracticeEvent]] = defaultdict(list)
    for ev in events:
        if ev.quest_id in visible_ids:
            events_by_quest[ev.quest_id].append(ev)

    today = date.today()
    resolved_future_days = future_days
    if resolved_future_days is None:
        resolved_future_days = 7
        if interview_date:
            with contextlib.suppress(ValueError):
                resolved_future_days = min(
                    30, max(7, (date.fromisoformat(interview_date) - today).days)
                )
    past = [today - timedelta(days=i) for i in range(window_days - 1, -1, -1)]
    future = [today + timedelta(days=i + 1) for i in range(resolved_future_days)]
    day_keys = [d.isoformat() for d in (past + future)]
    day_key_set = set(day_keys)

    cells_by_quest: dict[str, dict[str, str]] = defaultdict(dict)
    cell_events_by_quest: dict[str, dict[str, dict[str, Any]]] = defaultdict(dict)
    for ev in events:
        if ev.quest_id not in visible_ids:
            continue
        d_str = ev.event_date.date().isoformat()
        if d_str not in day_key_set:
            continue
        marker = (
            "first"
            if ev.event_type == "solve"
            else ("review_pass" if ev.success else "review_fail")
        )
        cells_by_quest[ev.quest_id][d_str] = marker
        cell_events_by_quest[ev.quest_id][d_str] = {
            "event_type": ev.event_type,
            "success": ev.success,
            "time_minutes": ev.time_minutes,
            "hints_used": ev.hints_used,
            "assistance_tracked": ev.assistance_tracked,
        }

    today_key = today.isoformat()
    event_days = {d for q_cells in cells_by_quest.values() for d in q_cells}
    past_event_days = [d for d in day_keys if d <= today_key and d in event_days]
    if past_event_days:
        first_active = min(past_event_days)
        day_keys = [d for d in day_keys if d >= first_active]
    else:
        # Show last 7 days + future when empty so the matrix stays clean.
        cutoff = (today - timedelta(days=6)).isoformat()
        day_keys = [d for d in day_keys if d >= cutoff]

    mistakes_by_quest: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for m in all_mistakes:
        mistakes_by_quest[m["quest_id"]].append(
            {
                "mistake_type": m["mistake_type"],
                "description": m["description"],
                "lesson_learned": m.get("lesson_learned"),
                "recurrence_count": m["recurrence_count"],
            }
        )

    concepts_by_pattern: dict[str, list[ConceptUnderstanding]] = defaultdict(list)
    for c in all_concepts:
        concepts_by_pattern[c.pattern_id].append(c)

    by_pattern: dict[str, list[dict[str, Any]]] = defaultdict(list)
    pattern_names: dict[str, str] = {}
    for p in problems:
        qid = p["problem_id"]
        pid = p["pattern_id"]
        pattern_names[pid] = p["pattern_name"]
        comp = completions.get(qid)
        if comp:
            due = review_due_date(
                comp.completed_at, comp.last_reviewed, comp.next_review_in
            )
            urgency = classify_review_urgency(due, today)
            status = "ok" if urgency == "upcoming" else urgency
            first_solved = comp.completed_at.date().isoformat()
            next_review = due.isoformat()
        else:
            status = "todo"
            first_solved = None
            next_review = None

        by_pattern[pid].append(
            {
                "problem_id": qid,
                "name": p["problem_name"],
                "difficulty": p["difficulty"],
                "slice": p["slice"],
                "status": status,
                "mastery_state": classify_mastery_status(
                    comp, events_by_quest.get(qid, [])
                ),
                "first_solved": first_solved,
                "next_review_date": next_review,
                "leetcode_url": p["leetcode_url"],
                "cells": cells_by_quest.get(qid, {}),
                "cell_events": cell_events_by_quest.get(qid, {}),
                "mistakes": mistakes_by_quest.get(qid, []),
            }
        )

    patterns_out = []
    for pid, probs in by_pattern.items():
        noted = [c for c in concepts_by_pattern.get(pid, []) if c.notes]
        noted.sort(
            key=lambda c: c.taught_at or c.diagnosed_at or datetime.min, reverse=True
        )
        patterns_out.append(
            {
                "pattern_id": pid,
                "pattern_name": pattern_names.get(pid, pid.replace("_", " ").title()),
                "done": sum(1 for pr in probs if pr["status"] != "todo"),
                "total": len(probs),
                "concept_notes": [
                    {"concept": c.concept, "notes": c.notes, "understood": c.understood}
                    for c in noted[:_MAX_CONCEPT_NOTES]
                ],
                "problems": probs,
            }
        )

    return {"days": day_keys, "today": today_key, "patterns": patterns_out}
