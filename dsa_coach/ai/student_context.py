"""Student context builder for dynamic system prompt injection."""

from __future__ import annotations

from datetime import date
from typing import TYPE_CHECKING

from ..constants import SLICE_READINESS
from ..domain.credit import POINTS, known_points
from ..services.dashboard_service import get_pattern_standings
from ..services.practice import current

if TYPE_CHECKING:
    from ..storage.db import Database
    from ..storage.models import Session


def _format_today_line(today: date | None = None) -> str:
    """One-line date grounding for the LLM.

    No other literal date is ever present in context otherwise (the static
    system prompts, get_dashboard's payload, and every other _format_*
    helper here all avoid raw dates) - without this, the model has no way to
    know what "today" is when reasoning about relative day-counts like
    "tomorrow" or "in 4 days". `today` is injectable for deterministic
    testing.
    """
    d = today or date.today()
    return f"Today: {d.isoformat()} ({d.strftime('%A')})"


def _format_mastery_snapshot(patterns: list) -> str:
    """Format pattern mastery levels for context injection."""
    if not patterns:
        return "No patterns started yet."

    lines = []
    for p in sorted(patterns, key=lambda x: x.score, reverse=True):
        pattern_name = p.pattern_id.replace("_", " ").title()
        detail = f"{p.solved} of {p.total} solved, {p.coded} coded"
        if p.mastered:
            detail += ", MASTERED"
        lines.append(f"- {pattern_name}: {p.score}% ({detail})")

    return "\n".join(lines) if lines else "No patterns started yet."


def _format_current_session(session) -> str:
    """Format current session context, strictly masking pattern labels in Blind Mode."""
    if not session:
        return "No active session."

    meta = getattr(session, "metadata", None) or {}
    blind_mode = bool(meta.get("blind_mode", False))

    parts = [f"Type: {session.session_type}"]
    if blind_mode:
        parts.append("BLIND MODE ACTIVE")
        if session.current_quest:
            quest_label = session.current_quest
            if session.current_pattern and quest_label.startswith(
                f"{session.current_pattern}_"
            ):
                quest_label = quest_label[len(session.current_pattern) + 1 :]
            parts.append(f"Problem: {quest_label.replace('_', ' ').title()}")
        parts.append(
            "RULE: Do NOT reveal or name the underlying pattern or category until the "
            "learner identifies it themselves or explicitly asks to reveal it."
        )
        return " | ".join(parts)

    if session.current_pattern:
        parts.append(f"Pattern: {session.current_pattern.replace('_', ' ').title()}")
    if session.current_quest:
        parts.append(f"Quest: {session.current_quest}")

    return " | ".join(parts)


def _format_concepts(concepts: list[dict]) -> str:
    """Format concept list for context injection."""
    if not concepts:
        return "None recorded."

    lines = []
    for c in concepts[:10]:  # Limit to 10 most relevant
        pattern = c.get("pattern_id", "").replace("_", " ").title()
        concept = c.get("concept", "Unknown")
        lines.append(f"- [{pattern}] {concept}")

    return "\n".join(lines) if lines else "None recorded."


def _format_mistakes(mistakes: list[dict]) -> str:
    """Format recurring mistakes for context injection."""
    if not mistakes:
        return "No recurring mistakes detected - great job!"

    lines = []
    for m in mistakes[:5]:
        # DB returns "type" not "mistake_type" from get_recurring_mistake_types
        mtype = (
            m.get("type", m.get("mistake_type", "unknown")).replace("_", " ").title()
        )
        count = m.get("count", 1)
        patterns = m.get("patterns", [])
        pattern_str = ", ".join(p.replace("_", " ").title() for p in patterns[:2])
        lines.append(f"- {mtype} (x{count}) in {pattern_str}")

    return "\n".join(lines) if lines else "No recurring mistakes detected."


def _format_due_reviews(reviews: list, *, blind_mode: bool = False) -> str:
    """Format spaced repetition queue, masking pattern labels when ``blind_mode`` is active."""
    if not reviews:
        return "No reviews due - all caught up!"

    lines = []
    for r in reviews[:5]:
        quest_id = (
            r.quest_id if hasattr(r, "quest_id") else r.get("quest_id", "Unknown")
        )
        pattern = r.pattern_id if hasattr(r, "pattern_id") else r.get("pattern_id", "")
        if blind_mode:
            display_title = quest_id
            if pattern and display_title.startswith(f"{pattern}_"):
                display_title = display_title[len(pattern) + 1 :]
            lines.append(f"- {display_title.replace('_', ' ').title()} (blind)")
        else:
            pattern_name = pattern.replace("_", " ").title()
            lines.append(f"- {quest_id} ({pattern_name})")

    return "\n".join(lines) if lines else "No reviews due."


def _format_wins(milestones: list[dict]) -> str:
    """Format recent wins for encouragement."""
    if not milestones:
        return "Keep going - first wins are coming!"

    lines = []
    for m in milestones[:3]:
        desc = m.get("description", "Achievement unlocked")
        achieved = m.get("achieved_at", "")[:10] if m.get("achieved_at") else ""
        lines.append(f"- {desc} ({achieved})")

    return "\n".join(lines) if lines else "Keep going!"


def _format_activity(activity: dict) -> str:
    """Format weekly activity summary."""
    if not activity:
        return "No activity this week yet."

    problems = activity.get("problems_solved", 0)
    # db.get_weekly_activity() returns "time_mins" and "patterns"; keep fallback
    # aliases ("time_spent_mins", "patterns_worked") for callers/tests using DailyLog keys.
    time_mins = activity.get("time_mins", activity.get("time_spent_mins", 0))
    patterns = activity.get("patterns", activity.get("patterns_worked", []))

    hours = time_mins // 60
    mins = time_mins % 60
    time_str = f"{hours}h {mins}m" if hours else f"{mins}m"
    pattern_str = ", ".join(p.replace("_", " ").title() for p in patterns[:3]) or "None"

    return f"Problems: {problems} | Time: {time_str} | Patterns: {pattern_str}"


async def _compute_slice_progress(db: Database, user_id: str) -> dict:
    """Compute Google L6 slice progress from completed quests using cached curriculum."""
    import json
    from pathlib import Path

    from .. import paths
    from ..curriculum import get_curriculum_data

    completed_quests = await db.get_completed_quests(user_id)
    completed_ids = {q.quest_id for q in completed_quests if q.success}

    quests_path = Path(__file__).parent.parent.parent / "quests.json"
    try:
        if quests_path.resolve() == paths.QUESTS_FILE.resolve():
            quests = get_curriculum_data()
        else:
            with quests_path.open() as f:
                quests = json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {
            "slice-1": {"total": 0, "done": 0},
            "slice-2": {"total": 0, "done": 0},
            "slice-3": {"total": 0, "done": 0},
        }

    slice_counts: dict[str, dict[str, int]] = {
        "slice-1": {"total": 0, "done": 0},
        "slice-2": {"total": 0, "done": 0},
        "slice-3": {"total": 0, "done": 0},
    }

    for pattern in quests.get("curriculum", {}).get("fast_track", []):
        for concept in pattern.get("concepts", []):
            for problem in concept.get("practice_problems", []):
                tags = problem.get("tags", [])
                for slice_tag in ["slice-1", "slice-2", "slice-3"]:
                    if slice_tag in tags:
                        slice_counts[slice_tag]["total"] += 1
                        if problem["problem_id"] in completed_ids:
                            slice_counts[slice_tag]["done"] += 1

    return slice_counts


def _format_slice_progress(slice_counts: dict) -> str:
    """Format slice progress for display with visual progress bars."""
    lines = []
    readiness_map = SLICE_READINESS

    for slice_tag in ["slice-1", "slice-2", "slice-3"]:
        counts = slice_counts.get(slice_tag, {"done": 0, "total": 0})
        done, total = counts["done"], counts["total"]
        pct = (done / total * 100) if total > 0 else 0
        filled = int(pct / 10)
        bar = "\u2588" * filled + "\u2591" * (10 - filled)
        readiness = readiness_map.get(slice_tag, "")
        status = (
            "\u2713 COMPLETE" if pct >= 100 else f"\u2192 {readiness} ready when done"
        )
        lines.append(
            f"- {slice_tag.upper()}: {bar} {done}/{total} ({pct:.0f}%) {status}"
        )

    return "\n".join(lines) if lines else "No slice data available."


def _get_current_slice(slice_counts: dict) -> str:
    """Determine which slice the student should focus on."""
    for slice_tag in ["slice-1", "slice-2", "slice-3"]:
        counts = slice_counts.get(slice_tag, {"done": 0, "total": 0})
        if counts["done"] < counts["total"]:
            return slice_tag.upper()
    return "ALL COMPLETE"


_SCAFFOLDING_TIERS: list[tuple[int, str]] = [
    (
        90,
        "EXPERT (90%+) \u2014 MINIMAL: peer-level optimization, interview simulation "
        "with full debrief.",
    ),
    (
        75,
        "ADVANCED (75-90%) \u2014 INTERVIEW-READY: mock conditions, timed problems, "
        "combined patterns.",
    ),
    (
        55,
        "PROFICIENT (55-75%) \u2014 LOW: edge cases, trade-offs, peer-like. "
        "Struggle limit 10 min.",
    ),
    (
        30,
        "DEVELOPING (30-55%) \u2014 MEDIUM: Socratic questions, hints on request. "
        "Struggle limit 5 min.",
    ),
    (
        0,
        "BEGINNER (0-30%) \u2014 HIGH: worked examples, explicit pattern naming. "
        "Struggle limit 2-3 min.",
    ),
]


def _compute_scaffolding_tier(current_pattern: str | None, patterns: list) -> str:
    """Compute the single applicable scaffolding-tier line for this turn.

    Replaces Pillar 6's full 5-tier table (in the static prompt) with one
    Python-computed line, since only the row matching the student's *current*
    state ever applies. Priority: the current focus pattern's own progress
    (most relevant signal) > average across all started patterns (no current
    focus, but some history) > "assess before scaffolding" (nothing started).
    A focus pattern with no recorded progress row is treated as fresh/0%
    (BEGINNER) rather than diluted by other patterns' averages, since
    scaffolding should match what's actually being taught right now.
    """
    if not patterns:
        return "SCAFFOLDING: no active focus \u2014 assess before scaffolding."

    progress_by_id = {p.pattern_id: p.score for p in patterns}

    if current_pattern:
        progress = progress_by_id.get(current_pattern, 0)
    else:
        progress = sum(progress_by_id.values()) / len(progress_by_id)

    for threshold, label in _SCAFFOLDING_TIERS:
        if progress >= threshold:
            return f"SCAFFOLDING: {label}"
    return f"SCAFFOLDING: {_SCAFFOLDING_TIERS[-1][1]}"  # pragma: no cover - unreachable


_NO_DATE_INTERVIEW_MODE = "INTERVIEW MODE: no date set \u2192 DEEP LEARNING (full Ladder Method, all 3 slices)."


def _compute_interview_mode(
    interview_date: str | None, today: date | None = None
) -> str:
    """Compute the single applicable interview-date coaching-mode line.

    Replaces both the static `<interview_timeline>` table and its
    `context_usage<interview_mode>` restatement with one computed line, since
    only the row matching days-until-interview ever applies. `today` is
    injectable for deterministic testing; defaults to the real current date.
    Band boundaries mirror the original table (>8 / 4-8 / 2-4 / <2 weeks /
    day-of-or-before), converted to days.
    """
    if not interview_date:
        return _NO_DATE_INTERVIEW_MODE

    try:
        target = date.fromisoformat(interview_date)
    except ValueError:
        return _NO_DATE_INTERVIEW_MODE

    days_left = (target - (today or date.today())).days

    if days_left < 0:
        return "INTERVIEW MODE: saved date has passed → DEEP LEARNING until a new date is set."
    if days_left > 56:
        return (
            "INTERVIEW MODE: >8 weeks out \u2192 DEEP LEARNING (full Ladder Method, "
            "all 3 slices, prioritize understanding over speed)."
        )
    if days_left > 28:
        return (
            "INTERVIEW MODE: 4-8 weeks out \u2192 BALANCED (pattern recognition + "
            "speed drills, weekly mocks, focus Slice 1 + 2)."
        )
    if days_left > 14:
        return (
            "INTERVIEW MODE: 2-4 weeks out \u2192 SIMULATION (timed problems daily, "
            "weak patterns only, Slice 1 only, integrate behavioral prep)."
        )
    if days_left > 1:
        return (
            "INTERVIEW MODE: <2 weeks out \u2192 CONFIDENCE BUILDING (review mastered "
            'patterns, NO new patterns, daily mocks with debrief, "you\'re ready" '
            "messaging)."
        )
    return (
        "INTERVIEW MODE: day before/of \u2192 NO NEW PROBLEMS, review one easy + one "
        'medium from strongest patterns, "sleep well, you\'ve got this."'
    )


def _compute_return_guidance(
    last_active_date: date | None, today: date | None = None
) -> str | None:
    """Return warm, no-guilt re-entry guidance when returning after a 3+ day work gap."""
    if last_active_date is None:
        return None
    ref = today or date.today()
    gap_days = (ref - last_active_date).days
    if gap_days < 3:
        return None
    return (
        f"RETURN CALIBRATION: Returning after {gap_days} days away — welcome them back "
        "warmly with ZERO guilt about overdue reviews; start with one fast confidence-building win."
    )


def _compute_time_budget_line(time_budget_mins: int | None) -> str | None:
    """Return explicit session pacing guidance for busy working professionals."""
    if time_budget_mins is None:
        return None
    if time_budget_mins <= 20:
        return (
            f"SESSION BUDGET: {time_budget_mins}-minute sprint — keep turns tight, "
            "prefer verbal/invariant reps over boilerplate code, and wrap up cleanly on time."
        )
    return (
        f"SESSION BUDGET: {time_budget_mins}-minute focused block — pace for depth, "
        "full implementation, edge-case testing, and a concise closing takeaway."
    )


async def _format_explanation(db: Database, session: Session | None) -> str | None:
    """Name the explanation points that the learner need not repeat."""
    if session is None or not session.current_quest or not hasattr(db, "get_attempts"):
        return None
    item = current(session)
    attempt = (
        await db.get_attempt(item["key"])
        if item
        else await db.get_open_practice(session.user_id, session.current_quest)
    )
    if attempt is None or attempt.status != "open":
        return None
    others = await db.get_attempts(attempt.user_id, attempt.quest_id)
    known = known_points(attempt, [a for a in others if a.id != attempt.id])
    if not known:
        return None
    accepted = ", ".join(p for p in POINTS if p in known)
    missing = ", ".join(p for p in POINTS if p not in known) or "nothing"
    return (
        f"EXPLANATION SO FAR: {accepted} accepted — do not ask for these again. "
        f"Still open: {missing}."
    )


async def build_student_context(
    db: Database,
    user_id: str = "default",
    session_id: str | None = None,
) -> str:
    """
    Build comprehensive student context for system prompt injection.

    This creates a rich understanding of the student for the agent,
    enabling truly adaptive, personalized coaching.

    Args:
        db: Database instance (must be connected)
        user_id: User identifier
        session_id: Optional explicit session ID (defaults to latest session)

    Returns:
        Formatted student context string for system prompt
    """
    # Gather all student data
    profile = await db.get_or_create_profile(user_id)
    due_reviews = await db.get_due_reviews(user_id)
    recurring_mistakes = await db.get_recurring_mistake_types(user_id)
    concepts_struggling = await db.get_struggling_concepts(user_id)
    concepts_mastered = await db.get_mastered_concepts(user_id)
    recent_wins = await db.get_recent_milestones(user_id, days=7)
    current_session = (
        await db.get_session(session_id) if session_id else None
    ) or await db.get_latest_session(user_id)
    weekly_activity = await db.get_weekly_activity(user_id)
    meta = getattr(current_session, "metadata", None) or {}
    source = meta.get("active_curriculum_mode") or meta.get("source")
    standings = await get_pattern_standings(db, user_id, source or "fast_track")
    patterns = [s for s in standings.values() if s.solved > 0 or s.score > 0]

    # Compute Google L6 slice progress
    slice_counts = await _compute_slice_progress(db, user_id)
    current_slice = _get_current_slice(slice_counts)
    blind_mode = bool(
        current_session
        and (getattr(current_session, "metadata", None) or {}).get("blind_mode", False)
    )

    # Build the context string
    context = f"""
{_format_today_line()}

## YOUR STUDENT: {profile.name}

### Mastery Levels
{_format_mastery_snapshot(patterns)}

### Google L6 Slice Progress (Current Focus: {current_slice})
{_format_slice_progress(slice_counts)}

### Current Session
{_format_current_session(current_session)}

### Concepts Mastered (build on these foundations)
{_format_concepts(concepts_mastered)}

### Concepts Struggling With (focus teaching here)
{_format_concepts(concepts_struggling)}

### Recurring Mistake Patterns (proactively address these)
{_format_mistakes(recurring_mistakes)}

### Spaced Repetition Queue ({len(due_reviews)} due)
{_format_due_reviews(due_reviews, blind_mode=blind_mode)}

### Recent Wins (reference for encouragement)
{_format_wins(recent_wins)}

### Engagement This Week
{_format_activity(weekly_activity)}
"""

    # Always include computed scaffolding tier, interview mode, time budget, and return calibration.
    current_pattern = current_session.current_pattern if current_session else None
    scaffolding_line = _compute_scaffolding_tier(current_pattern, patterns)
    interview_line = _compute_interview_mode(getattr(profile, "interview_date", None))
    session_meta = (
        getattr(current_session, "metadata", None) or {} if current_session else {}
    )
    budget_raw = session_meta.get("time_budget_mins")
    budget_line = _compute_time_budget_line(
        int(budget_raw) if isinstance(budget_raw, int) else None
    )

    last_event_date: date | None = None
    if hasattr(db, "get_practice_events"):
        events = await db.get_practice_events(user_id)
        if events:
            last_event_date = max(e.event_date.date() for e in events)
    return_line = _compute_return_guidance(last_event_date)

    guidance_lines = [scaffolding_line, interview_line]
    if budget_line:
        guidance_lines.append(budget_line)
    if return_line:
        guidance_lines.append(return_line)
    if explanation_line := await _format_explanation(db, current_session):
        guidance_lines.append(explanation_line)

    guidance_block = "\n".join(guidance_lines)
    context += f"""
### Adaptive Guidance (computed this turn)
{guidance_block}
"""

    return context
