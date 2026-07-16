"""Data loading and transformation for the dashboard.

This module handles all database queries and data transformations
needed by the Streamlit dashboard.
"""

from __future__ import annotations

import json
from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path

from dsa_coach.domain.readiness import (
    classify_review_urgency,
    compute_readiness,
    review_due_date,
)
from dsa_coach.storage.models import QuestCompletion
from dsa_coach.storage.sync import SyncDatabase

# Dashboard viewing lens: maps a human label to the curriculum mode it filters
# to. ``None`` means the full union (fast_track + neetcode_150). The dashboard
# defaults to "Fast Track" so the extra NeetCode problems don't overwhelm the
# fast_track-first workflow until the user opts in.
CURRICULUM_SOURCE_MODES: dict[str, str | None] = {
    "Fast Track": "fast_track",
    "NeetCode 150": "neetcode_150",
    "All": None,
}


def load_quests_json() -> dict:
    """Load quests.json data."""
    quests_path = Path(__file__).parent.parent.parent / "quests.json"
    with quests_path.open() as f:
        return json.load(f)


def load_slice_problem_ids() -> dict[str, set[str]]:
    """Load problem IDs organized by slice tag.

    Returns:
        Dict mapping slice tag (e.g., 'slice-1') to set of problem IDs.
    """
    quests = load_quests_json()
    slices: dict[str, set[str]] = {
        "slice-1": set(),
        "slice-2": set(),
        "slice-3": set(),
    }

    for pattern in quests.get("curriculum", {}).get("fast_track", []):
        for concept in pattern.get("concepts", []):
            for problem in concept.get("practice_problems", []):
                tags = problem.get("tags", [])
                problem_id = problem.get("problem_id", "")
                for slice_tag in ["slice-1", "slice-2", "slice-3"]:
                    if slice_tag in tags and "google-l6" in tags:
                        slices[slice_tag].add(problem_id)

    return slices


def load_all_problems(source: str | None = None) -> list[dict]:
    """Load problems from quests.json with metadata.

    The dashboard mirrors what the agent can see and what exists in the DB —
    the union of fast_track + neetcode_150 (deduped by ``problem_id``, with
    fast_track winning on metadata ties). Each row is tagged with its
    ``source`` mode so the dashboard can offer a per-curriculum viewing lens.

    Args:
        source: When set to a curriculum mode ("fast_track" or "neetcode_150"),
            restrict the result to that mode (the dashboard's viewing lens).
            ``None`` returns the full deduped union.
    """
    quests = load_quests_json()
    problems: list[dict] = []

    seen: set[str] = set()
    for mode in ["fast_track", "neetcode_150"]:
        for pattern in quests.get("curriculum", {}).get(mode, []):
            pattern_id = pattern.get("pattern_id", "")
            pattern_name = pattern.get("pattern_name", "")

            for concept in pattern.get("concepts", []):
                for problem in concept.get("practice_problems", []):
                    problem_id = problem.get("problem_id", "")
                    if not problem_id or problem_id in seen:
                        continue
                    seen.add(problem_id)

                    tags = problem.get("tags", [])

                    slice_num = 0
                    for i in [1, 2, 3]:
                        if f"slice-{i}" in tags:
                            slice_num = i
                            break

                    problems.append(
                        {
                            "problem_id": problem_id,
                            "problem_name": problem.get("problem_name", ""),
                            "pattern_id": pattern_id,
                            "pattern_name": pattern_name,
                            "difficulty": problem.get("difficulty", "medium"),
                            # NeetCode entries store their link under "url" only;
                            # fall back to it so every row stays clickable.
                            "leetcode_url": (
                                problem.get("leetcode_url") or problem.get("url") or ""
                            ),
                            "tags": tags,
                            "slice": slice_num,
                            "is_google_l6": "google-l6" in tags,
                            "source": mode,
                        }
                    )

    if source:
        problems = [p for p in problems if p["source"] == source]

    return problems


def _source_quest_ids(source: str | None) -> set[str] | None:
    """Problem IDs visible under a curriculum lens, or ``None`` for the union.

    Used to scope completion-derived views (velocity, streak, review queue) to
    the dashboard's active source so every Command Center widget agrees.
    """
    if source is None:
        return None
    return {p["problem_id"] for p in load_all_problems(source)}


def get_foundation_progress(db: SyncDatabase, user_id: str = "default") -> dict:
    """Get progress on foundation (non-slice) problems.

    Foundation problems are those completed that don't have slice tags.
    """
    completed = db.get_completed_quests(user_id)
    slice_ids = set()
    for s in load_slice_problem_ids().values():
        slice_ids.update(s)

    foundation_completions = [c for c in completed if c.quest_id not in slice_ids]

    # Get unique patterns touched
    patterns_touched = list({c.pattern_id for c in foundation_completions})

    return {
        "completed": len(foundation_completions),
        "problems": foundation_completions,
        "patterns_touched": patterns_touched,
    }


def get_slice_progress(db: SyncDatabase, user_id: str = "default") -> list[dict]:
    """Calculate progress for each slice (1, 2, 3)."""
    completed_ids = {c.quest_id for c in db.get_completed_quests(user_id)}
    slices_map = load_slice_problem_ids()
    all_problems = load_all_problems()

    slice_names = {1: "Foundation", 2: "Expansion", 3: "Mastery"}
    readiness_pcts = {1: 70, 2: 85, 3: 93}

    slices = []
    for slice_num in [1, 2, 3]:
        slice_tag = f"slice-{slice_num}"
        slice_problem_ids = slices_map.get(slice_tag, set())

        # Get full problem data for this slice
        slice_problems = [
            p for p in all_problems if p["problem_id"] in slice_problem_ids
        ]

        # Add completion status to each problem
        for p in slice_problems:
            p["completed"] = p["problem_id"] in completed_ids

        done_count = sum(1 for p in slice_problems if p["completed"])

        slices.append(
            {
                "slice": slice_num,
                "name": slice_names[slice_num],
                "readiness_pct": readiness_pcts[slice_num],
                "total": len(slice_problems),
                "completed": done_count,
                "problems": slice_problems,
            }
        )

    return slices


def get_pattern_progress_data(
    db: SyncDatabase, user_id: str = "default", source: str | None = None
) -> list[dict]:
    """Get pattern progress with progress score and problem counts.

    ``source`` restricts both the visible patterns and their problem counts to
    a single curriculum lens (see :func:`load_all_problems`).
    """
    patterns = db.get_all_pattern_progress(user_id)
    all_problems = load_all_problems(source)
    completed_ids = {c.quest_id for c in db.get_completed_quests(user_id)}

    # Count problems per pattern
    pattern_totals: dict[str, int] = defaultdict(int)
    pattern_completed: dict[str, int] = defaultdict(int)
    for p in all_problems:
        pattern_totals[p["pattern_id"]] += 1
        if p["problem_id"] in completed_ids:
            pattern_completed[p["pattern_id"]] += 1

    # Build result with all patterns that have problems
    result = []
    pattern_dict = {p.pattern_id: p for p in patterns}

    # Get unique pattern_ids from problems
    pattern_ids = {p["pattern_id"] for p in all_problems}

    for pid in sorted(pattern_ids):
        pattern_prog = pattern_dict.get(pid)
        current_progress = pattern_prog.progress if pattern_prog else 0
        mastered = pattern_prog.mastered if pattern_prog else False

        # Determine status
        completed = pattern_completed.get(pid, 0)
        total = pattern_totals.get(pid, 0)

        if mastered:
            status = "MASTERED"
        elif current_progress >= 80:
            status = "Strong"
        elif completed > 0:
            status = "In Progress"
        else:
            status = "Not Started"

        # Flag critical gaps (0% on important patterns)
        is_critical_gap = (
            current_progress == 0
            and total > 0
            and pid in ["dynamic_programming", "graphs", "trees", "backtracking"]
        )

        result.append(
            {
                "pattern_id": pid,
                "pattern_name": pid.replace("_", " ").title(),
                "progress": current_progress,
                "completed": completed,
                "total": total,
                "mastered": mastered,
                "status": status,
                "is_critical_gap": is_critical_gap,
            }
        )

    # Sort by progress ascending (weakest first)
    result.sort(key=lambda x: (x["progress"], x["pattern_id"]))

    return result


def get_velocity_metrics(
    db: SyncDatabase, user_id: str = "default", source: str | None = None
) -> dict:
    """Calculate velocity metrics from completion timestamps.

    ``source`` scopes the counts to a single curriculum lens so the activity
    heatmap and pace reflect the same set as the rest of the dashboard.
    """
    completions = db.get_completed_quests(user_id)
    visible = _source_quest_ids(source)
    if visible is not None:
        completions = [c for c in completions if c.quest_id in visible]

    if not completions:
        return {
            "weekly": {},
            "daily": {},
            "avg_per_week": 0.0,
            "best_week": 0,
            "power_day": None,
            "calendar_data": [],
        }

    # Group by ISO week (year, week)
    weekly: dict[tuple[int, int], int] = defaultdict(int)
    # Group by day of week
    daily: dict[str, int] = defaultdict(int)
    # Group by date for calendar
    by_date: dict[date, int] = defaultdict(int)

    for c in completions:
        dt = c.completed_at
        iso = dt.isocalendar()
        weekly[(iso.year, iso.week)] += 1
        daily[dt.strftime("%a")] += 1
        by_date[dt.date()] += 1

    # Calculate averages
    weeks_list = sorted(weekly.keys())
    if len(weeks_list) > 1:
        # Calculate average excluding current week if it's partial
        avg = sum(weekly.values()) / len(weeks_list)
    else:
        avg = sum(weekly.values())

    best_week = max(weekly.values()) if weekly else 0
    power_day = max(daily, key=daily.get) if daily else None

    # Format weekly data for display
    weekly_display = {}
    for (year, week), count in sorted(weekly.items(), reverse=True)[:8]:
        # Get the Monday of that week for display
        week_start = datetime.strptime(f"{year}-W{week:02d}-1", "%Y-W%W-%w").date()
        week_label = f"Week of {week_start.strftime('%b %d')}"
        weekly_display[week_label] = count

    # Build calendar data (last 42 days for 6 weeks)
    calendar_data = []
    today = date.today()
    for i in range(41, -1, -1):
        d = today - timedelta(days=i)
        calendar_data.append(
            {
                "date": d,
                "count": by_date.get(d, 0),
                "weekday": d.strftime("%a"),
                "iso_week": d.isocalendar().week,
            }
        )

    return {
        "weekly": weekly_display,
        "daily": dict(daily),
        "avg_per_week": round(avg, 1),
        "best_week": best_week,
        "power_day": power_day,
        "calendar_data": calendar_data,
        "by_date": {str(k): v for k, v in by_date.items()},
    }


def calculate_streak(
    db: SyncDatabase, user_id: str = "default", source: str | None = None
) -> int:
    """Calculate current streak in consecutive days (optionally one ``source``)."""
    completions = db.get_completed_quests(user_id)
    visible = _source_quest_ids(source)
    if visible is not None:
        completions = [c for c in completions if c.quest_id in visible]
    if not completions:
        return 0

    dates = sorted({c.completed_at.date() for c in completions}, reverse=True)

    # Check if there's activity today or yesterday
    today = date.today()
    if not dates or dates[0] < today - timedelta(days=1):
        return 0

    streak = 1
    for i in range(1, len(dates)):
        if (dates[i - 1] - dates[i]).days == 1:
            streak += 1
        else:
            break

    return streak


def get_all_problems_with_status(
    db: SyncDatabase, user_id: str = "default", source: str | None = None
) -> list[dict]:
    """Get all problems with their completion status (optionally one ``source``)."""
    all_problems = load_all_problems(source)
    completions = db.get_completed_quests(user_id)

    # Build lookup for completion data
    completion_map: dict[str, QuestCompletion] = {c.quest_id: c for c in completions}

    for p in all_problems:
        completion = completion_map.get(p["problem_id"])
        if completion:
            p["status"] = "Done"
            p["completed_at"] = completion.completed_at
            p["time_minutes"] = completion.time_minutes
            p["hints_used"] = completion.hints_used
        else:
            p["status"] = "Todo"
            p["completed_at"] = None
            p["time_minutes"] = None
            p["hints_used"] = None

    return all_problems


def get_due_reviews_data(
    db: SyncDatabase, user_id: str = "default", source: str | None = None
) -> list[dict]:
    """Get quests due for review with details (optionally scoped to ``source``)."""
    due = db.get_due_reviews(user_id)
    visible = _source_quest_ids(source)
    if visible is not None:
        due = [c for c in due if c.quest_id in visible]
    result = []

    for c in due:
        days_since = (date.today() - c.completed_at.date()).days
        result.append(
            {
                "quest_id": c.quest_id,
                "pattern_id": c.pattern_id,
                "completed_at": c.completed_at,
                "days_since": days_since,
                "review_count": c.review_count,
            }
        )

    return result


def get_countdown(db: SyncDatabase, user_id: str = "default") -> dict | None:
    """Days remaining until the interview, or None if no date is set."""
    iso = db.get_interview_date(user_id)
    if not iso:
        return None
    interview = date.fromisoformat(iso)
    days_left = (interview - date.today()).days
    return {"interview_date": iso, "days_left": days_left}


def get_review_queue(
    db: SyncDatabase, user_id: str = "default", source: str | None = None
) -> dict[str, list[dict]]:
    """All completed problems bucketed by review urgency.

    Uses the same classifier as the matrix row dots, so the two never disagree.
    ``source`` scopes the queue to a single curriculum lens.
    """
    today = date.today()
    visible = _source_quest_ids(source)
    buckets: dict[str, list[dict]] = {"overdue": [], "due_today": [], "upcoming": []}
    for c in db.get_completed_quests(user_id):
        if visible is not None and c.quest_id not in visible:
            continue
        due = review_due_date(c.completed_at, c.last_reviewed, c.next_review_in)
        urgency = classify_review_urgency(due, today)
        buckets[urgency].append(
            {
                "quest_id": c.quest_id,
                "pattern_id": c.pattern_id,
                "due_date": due.isoformat(),
                "days_overdue": (today - due).days,
                "review_count": c.review_count,
            }
        )
    buckets["overdue"].sort(key=lambda r: r["days_overdue"], reverse=True)
    buckets["due_today"].sort(key=lambda r: r["quest_id"])
    buckets["upcoming"].sort(key=lambda r: r["due_date"])
    return buckets


_MAX_CONCEPT_NOTES = 6


def _trim_mistake(m: dict) -> dict:
    """Keep only the fields the hover tooltip needs from a raw ``mistakes`` row."""
    return {
        "mistake_type": m["mistake_type"],
        "description": m["description"],
        "lesson_learned": m.get("lesson_learned"),
        "recurrence_count": m["recurrence_count"],
    }


def _pattern_mistakes(db: SyncDatabase, user_id: str, pattern_id: str) -> dict:
    """One pattern's mistakes: a recurrence-ordered flat list plus a per-quest grouping.

    Calls ``get_pattern_mistakes`` exactly once for ``pattern_id``. Callers looping over
    multiple problems in the same pattern must cache the result themselves (see
    ``get_practice_matrix``) so this stays "once per pattern", not "once per problem".
    """
    raw = db.get_pattern_mistakes(user_id, pattern_id)
    flat = [_trim_mistake(m) for m in raw]
    by_quest: dict[str, list[dict]] = defaultdict(list)
    for m, trimmed in zip(raw, flat, strict=True):
        by_quest[m["quest_id"]].append(trimmed)
    return {"flat": flat, "by_quest": by_quest}


def _recent_concept_notes(
    db: SyncDatabase, user_id: str, pattern_id: str, cap: int = _MAX_CONCEPT_NOTES
) -> tuple[list[dict], int]:
    """Concepts with a non-empty note for one pattern, most-recently-taught first.

    Capped at ``cap`` entries: some patterns accumulate many near-duplicate concept
    names (real example: ``trees`` has 21 noted rows for ~8-10 genuinely distinct
    concepts), so showing everything would be unreadable. Returns ``(shown, total)`` so
    the caller can render a "+N more" hint.
    """
    noted = [c for c in db.get_pattern_concepts(user_id, pattern_id) if c.notes]
    noted.sort(
        key=lambda c: c.taught_at or c.diagnosed_at or datetime.min, reverse=True
    )
    shown = [
        {"concept": c.concept, "notes": c.notes, "understood": c.understood}
        for c in noted[:cap]
    ]
    return shown, len(noted)


def get_practice_matrix(
    db: SyncDatabase,
    window_days: int = 21,
    future_days: int = 7,
    interview_date: str | None = None,
    user_id: str = "default",
    source: str | None = None,
) -> dict:
    """Build a problem x day matrix from practice_events.

    Rows = every curriculum problem (done or not) for the selected ``source``
    lens, grouped by pattern. Cells (only within the window) describe the day's
    event; the row status dot is the current review state, from the same
    classifier as the review queue. The past window starts from the first day
    with any activity (trimmed). The future window extends to ``interview_date``
    when set, otherwise ``future_days`` days ahead.

    Each problem row also carries ``cell_events`` (the raw per-day event facts behind
    each ``cells`` marker: event type, pass/fail, hints used, time spent) and
    ``mistakes`` (mistakes logged for that exact ``quest_id``) for an event-cell hover.
    Each pattern also carries pattern-wide ``mistakes``, ``concept_notes`` +
    ``concept_notes_total``, and ``struggling_concepts`` for a pattern-header hover.
    See docs/superpowers/specs/2026-07-06-matrix-mistake-hover-design.md.
    """
    problems = load_all_problems(source)
    events = db.get_practice_events(user_id)
    completions = {c.quest_id: c for c in db.get_completed_quests(user_id)}

    struggling_by_pattern: dict[str, list[dict]] = defaultdict(list)
    for c in db.get_struggling_concepts(user_id):
        struggling_by_pattern[c["pattern_id"]].append(c)

    today = date.today()
    if interview_date:
        interview = date.fromisoformat(interview_date)
        future_days = max(0, (interview - today).days)
    past = [today - timedelta(days=i) for i in range(window_days - 1, -1, -1)]
    future = [today + timedelta(days=i + 1) for i in range(future_days)]
    days = past + future
    day_keys = [d.isoformat() for d in days]
    day_key_set = set(day_keys)

    cells_by_quest: dict[str, dict[str, str]] = defaultdict(dict)
    cell_events_by_quest: dict[str, dict[str, dict]] = defaultdict(dict)
    for e in events:
        d = e.event_date.date().isoformat()
        if d not in day_key_set:
            continue
        if e.event_type == "solve":
            marker = "first"
        else:
            marker = "review_pass" if e.success else "review_fail"
        cells_by_quest[e.quest_id][d] = marker
        cell_events_by_quest[e.quest_id][d] = {
            "event_type": e.event_type,
            "success": e.success,
            "time_minutes": e.time_minutes,
            "hints_used": e.hints_used,
        }

    # Trim leading empty past-day columns: find the earliest day that has any
    # event and drop everything before it, keeping at least today + future days.
    today_key = today.isoformat()
    event_days = {d for quest_cells in cells_by_quest.values() for d in quest_cells}
    past_event_days = [d for d in day_keys if d <= today_key and d in event_days]
    if past_event_days:
        first_active = min(past_event_days)
        day_keys = [d for d in day_keys if d >= first_active]

    mistake_cache: dict[str, dict] = {}
    by_pattern: dict[str, list[dict]] = defaultdict(list)
    for p in problems:
        qid = p["problem_id"]
        pid = p["pattern_id"]
        if pid not in mistake_cache:
            mistake_cache[pid] = _pattern_mistakes(db, user_id, pid)
        comp = completions.get(qid)
        if comp:
            due = review_due_date(
                comp.completed_at, comp.last_reviewed, comp.next_review_in
            )
            urgency = classify_review_urgency(due, today)
            status = "ok" if urgency == "upcoming" else urgency
            first_solved = comp.completed_at.date().isoformat()
            next_review_date = due.isoformat()
        else:
            status = "todo"
            first_solved = None
            next_review_date = None
        by_pattern[pid].append(
            {
                "name": p["problem_name"],
                "slice": p["slice"],
                "status": status,
                "first_solved": first_solved,
                "next_review_date": next_review_date,
                "leetcode_url": p.get("leetcode_url") or "",
                "cells": cells_by_quest.get(qid, {}),
                "cell_events": cell_events_by_quest.get(qid, {}),
                "mistakes": mistake_cache[pid]["by_quest"].get(qid, []),
            }
        )

    patterns_out = []
    for pid, probs in by_pattern.items():
        concept_notes, concept_notes_total = _recent_concept_notes(db, user_id, pid)
        patterns_out.append(
            {
                "pattern": pid,
                "pattern_name": pid.replace("_", " ").title(),
                "problems": probs,
                "done": sum(1 for p in probs if p["status"] != "todo"),
                "total": len(probs),
                "mistakes": mistake_cache[pid]["flat"],
                "concept_notes": concept_notes,
                "concept_notes_total": concept_notes_total,
                "struggling_concepts": struggling_by_pattern.get(pid, []),
            }
        )
    return {"days": day_keys, "patterns": patterns_out}


def get_dashboard_data(user_id: str = "default", source: str | None = None) -> dict:
    """Main aggregator function that returns all dashboard data.

    ``source`` selects the curriculum viewing lens ("fast_track" /
    "neetcode_150" / ``None`` for the full union). It filters every
    problem-derived view consistently so counts, percentages, the matrix and
    the review queue all reflect the same set. Slice coverage is intentionally
    unaffected — slices are a fast_track-only construct.
    """
    with SyncDatabase() as db:
        foundation = get_foundation_progress(db, user_id)
        slices = get_slice_progress(db, user_id)
        patterns = get_pattern_progress_data(db, user_id, source)
        velocity = get_velocity_metrics(db, user_id, source)
        problems = get_all_problems_with_status(db, user_id, source)
        due_reviews = get_due_reviews_data(db, user_id, source)
        streak = calculate_streak(db, user_id, source)

        # Calculate totals for Google L6 slices
        total_slice_problems = sum(s["total"] for s in slices)
        total_slice_completed = sum(s["completed"] for s in slices)

        # Command Center derived data
        countdown = get_countdown(db, user_id)
        review_queue = get_review_queue(db, user_id, source)
        solved_total = sum(1 for p in problems if p["status"] == "Done")
        total_problems = len(problems)
        readiness_estimate = compute_readiness(
            solved_total, total_problems, len(review_queue["overdue"])
        )
        interview_iso = countdown["interview_date"] if countdown else None
        matrix = get_practice_matrix(
            db, interview_date=interview_iso, user_id=user_id, source=source
        )

        return {
            "source": source,
            "foundation": foundation,
            "slices": slices,
            "patterns": patterns,
            "velocity": velocity,
            "problems": problems,
            "due_reviews": due_reviews,
            "streak": streak,
            "total_slice_problems": total_slice_problems,
            "total_slice_completed": total_slice_completed,
            "countdown": countdown,
            "review_queue": review_queue,
            "readiness_estimate": readiness_estimate,
            "solved_total": solved_total,
            "total_problems": total_problems,
            "matrix": matrix,
        }


def estimate_completion_weeks(remaining: int, pace: float) -> float | None:
    """Estimate weeks to completion at given pace."""
    if pace <= 0:
        return None
    return round(remaining / pace, 1)


def normalize_tab(
    value: str | None, labels: list[str], default: str | None = None
) -> str:
    """Resolve a (possibly stale) tab value to a valid tab label.

    Used to restore the active dashboard tab from the URL query string on
    refresh. Falls back to ``default`` (when it is itself valid) and otherwise
    to the first label, so a tampered/outdated URL never breaks rendering.
    """
    if value in labels:
        return value
    if default in labels:
        return default
    return labels[0]
