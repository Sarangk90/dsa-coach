"""Practice Matrix data builder (problem x day grid with hover context).

Separated from ``dsa_coach/web/data.py`` to keep both modules concise and
maintainable. Uses bulk DB queries (``get_all_mistakes`` / ``get_all_concepts``)
when available to avoid per-pattern N+1 round-trips.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, timedelta
from typing import Any

from dsa_coach.domain.readiness import classify_review_urgency, review_due_date
from dsa_coach.storage.models import ConceptUnderstanding, QuestCompletion
from dsa_coach.storage.sync import SyncDatabase

_MAX_CONCEPT_NOTES = 6


def _trim_mistake(m: dict) -> dict:
    """Keep only the fields the hover tooltip needs from a raw ``mistakes`` row."""
    return {
        "mistake_type": m["mistake_type"],
        "description": m["description"],
        "lesson_learned": m.get("lesson_learned"),
        "recurrence_count": m["recurrence_count"],
    }


def _group_pattern_mistakes(raw: list[dict]) -> dict:
    """Group a pattern's mistake rows into flat list + per-quest dict."""
    flat = [_trim_mistake(m) for m in raw]
    by_quest: dict[str, list[dict]] = defaultdict(list)
    for m, trimmed in zip(raw, flat, strict=True):
        by_quest[m["quest_id"]].append(trimmed)
    return {"flat": flat, "by_quest": by_quest}


def _pattern_mistakes(db: SyncDatabase, user_id: str, pattern_id: str) -> dict:
    """One pattern's mistakes: a recurrence-ordered flat list plus a per-quest grouping."""
    return _group_pattern_mistakes(db.get_pattern_mistakes(user_id, pattern_id))


def _format_concept_notes(
    concepts: list[ConceptUnderstanding], cap: int = _MAX_CONCEPT_NOTES
) -> tuple[list[dict], int]:
    """Select up to ``cap`` most-recently-taught concepts with non-empty notes."""
    noted = [c for c in concepts if c.notes]
    noted.sort(
        key=lambda c: c.taught_at or c.diagnosed_at or datetime.min, reverse=True
    )
    shown = [
        {"concept": c.concept, "notes": c.notes, "understood": c.understood}
        for c in noted[:cap]
    ]
    return shown, len(noted)


def _recent_concept_notes(
    db: SyncDatabase, user_id: str, pattern_id: str, cap: int = _MAX_CONCEPT_NOTES
) -> tuple[list[dict], int]:
    """Concepts with a non-empty note for one pattern, most-recently-taught first."""
    return _format_concept_notes(db.get_pattern_concepts(user_id, pattern_id), cap=cap)


def _load_mistakes_by_pattern(
    db: SyncDatabase, user_id: str, pattern_ids: set[str]
) -> dict[str, dict]:
    """Load mistakes for all patterns in a single bulk query when supported."""
    if hasattr(type(db), "get_all_mistakes"):
        raw_by_pattern: dict[str, list[dict]] = defaultdict(list)
        for m in db.get_all_mistakes(user_id):
            raw_by_pattern[m["pattern_id"]].append(m)
        return {
            pid: _group_pattern_mistakes(raw_by_pattern.get(pid, []))
            for pid in pattern_ids
        }
    return {pid: _pattern_mistakes(db, user_id, pid) for pid in pattern_ids}


def _load_concepts_by_pattern(
    db: SyncDatabase, user_id: str, pattern_ids: set[str]
) -> dict[str, tuple[list[dict], int]]:
    """Load concept notes for all patterns in a single bulk query when supported."""
    if hasattr(type(db), "get_all_concepts"):
        raw_by_pattern: dict[str, list[ConceptUnderstanding]] = defaultdict(list)
        for c in db.get_all_concepts(user_id):
            raw_by_pattern[c.pattern_id].append(c)
        return {
            pid: _format_concept_notes(raw_by_pattern.get(pid, []))
            for pid in pattern_ids
        }
    return {pid: _recent_concept_notes(db, user_id, pid) for pid in pattern_ids}


def get_practice_matrix(
    db: SyncDatabase,
    window_days: int = 21,
    future_days: int = 7,
    interview_date: str | None = None,
    user_id: str = "default",
    source: str | None = None,
    *,
    problems: list[dict[str, Any]] | None = None,
    completions_list: list[QuestCompletion] | None = None,
) -> dict:
    """Build a problem x day matrix from practice_events.

    Rows = every curriculum problem (done or not) for the selected ``source``
    lens, grouped by pattern. Cells (only within the window) describe the day's
    event; the row status dot is the current review state, from the same
    classifier as the review queue.
    """
    from dsa_coach.web.data import load_all_problems

    problem_rows = problems if problems is not None else load_all_problems(source)
    events = db.get_practice_events(user_id)
    comp_source = (
        completions_list
        if completions_list is not None
        else db.get_completed_quests(user_id)
    )
    completions = {c.quest_id: c for c in comp_source}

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

    visible_ids = {p["problem_id"] for p in problem_rows}
    cells_by_quest: dict[str, dict[str, str]] = defaultdict(dict)
    cell_events_by_quest: dict[str, dict[str, dict]] = defaultdict(dict)
    for e in events:
        if e.quest_id not in visible_ids:
            continue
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

    # Trim leading empty past-day columns: keep from first active day onward.
    today_key = today.isoformat()
    event_days = {d for quest_cells in cells_by_quest.values() for d in quest_cells}
    past_event_days = [d for d in day_keys if d <= today_key and d in event_days]
    if past_event_days:
        first_active = min(past_event_days)
        day_keys = [d for d in day_keys if d >= first_active]

    pattern_ids = {p["pattern_id"] for p in problem_rows}
    mistake_cache = _load_mistakes_by_pattern(db, user_id, pattern_ids)
    concept_cache = _load_concepts_by_pattern(db, user_id, pattern_ids)

    by_pattern: dict[str, list[dict]] = defaultdict(list)
    for p in problem_rows:
        qid = p["problem_id"]
        pid = p["pattern_id"]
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
        concept_notes, concept_notes_total = concept_cache[pid]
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
