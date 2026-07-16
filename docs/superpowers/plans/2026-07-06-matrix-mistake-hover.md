# Practice Matrix Mistake/Learning Hover Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add hover tooltips to the Practice Matrix so hovering a solve/review day-box shows that day's facts plus any mistakes logged for that problem, and hovering a pattern header shows pattern-wide mistakes, struggling concepts, and concept notes — all from data already in `coach.db`.

**Architecture:** Two additive layers, no schema/agent changes. (1) `dsa_coach/web/data.py`'s `get_practice_matrix()` gains new per-problem and per-pattern fields, sourced from existing `Database`/`SyncDatabase` methods (`get_pattern_mistakes`, `get_pattern_concepts`, `get_struggling_concepts` — all already exist). (2) A new pure-function module `dsa_coach/web/matrix_tooltips.py` builds the (HTML-escaped) tooltip markup — kept separate from `dashboard.py` (already 908 lines) so it's independently unit-testable with no Streamlit mocking. `dashboard.py` wires the two together with minimal changes to `_problem_row_html` and `_pattern_summary_html`.

**Tech Stack:** Python 3.11+, Streamlit (`unsafe_allow_html=True` markdown, unchanged), SQLite via existing `SyncDatabase`, pytest.

**Design doc:** `docs/superpowers/specs/2026-07-06-matrix-mistake-hover-design.md` — read this first for the *why* behind every non-obvious decision below (pattern-scoped recurrence wording, HTML-escaping requirement, concept-notes cap, tooltip anchor direction, etc.). This plan implements that spec section-by-section.

---

## Task 1: Data layer — new fields on `get_practice_matrix`

**Files:**
- Modify: `dsa_coach/web/data.py:471-560` (the `get_practice_matrix` function)
- Test: `tests/web/test_practice_matrix.py`

This task adds four new pieces of data, all read-only, all from methods that already exist on `SyncDatabase`:
- `cell_events` (per problem): the raw facts behind each `cells` marker.
- `mistakes` (per problem): mistakes matching that problem's `quest_id`.
- `mistakes`, `concept_notes` + `concept_notes_total`, `struggling_concepts` (per pattern).

- [ ] **Step 1: Write the failing tests**

Add to `tests/web/test_practice_matrix.py`. First, update the imports at the top of the file:

```python
"""Tests for the Practice Matrix aggregator."""

from datetime import date, datetime, timedelta

from dsa_coach.storage.models import ConceptUnderstanding, QuestCompletion
from dsa_coach.storage.sync import SyncDatabase
from dsa_coach.web.data import get_practice_matrix
```

Then append these test functions to the end of the file:

```python
def test_matrix_exposes_cell_events_with_hints_and_time(tmp_path):
    """cell_events keeps the full per-day event facts behind each `cells` marker
    (hints/time were previously read from practice_events and then discarded)."""
    db_path = tmp_path / "cell_events.db"
    with SyncDatabase(db_path) as db:
        now = datetime.now()
        db.upsert_quest_completion(
            QuestCompletion(
                id="default_arrays_hashing_two_sum",
                user_id="default",
                quest_id="arrays_hashing_two_sum",
                pattern_id="arrays_hashing",
                completed_at=now,
                last_reviewed=now,
                next_review_in=1,
                success=True,
            )
        )
        db.add_practice_event(
            user_id="default",
            quest_id="arrays_hashing_two_sum",
            pattern_id="arrays_hashing",
            event_type="solve",
            success=True,
            hints_used=2,
            time_minutes=18,
            event_date=now,
        )
        matrix = get_practice_matrix(db, window_days=7, user_id="default")

    all_rows = [p for pat in matrix["patterns"] for p in pat["problems"]]
    two_sum = next(r for r in all_rows if r["name"].lower().startswith("two sum"))
    today_key = date.today().isoformat()
    # Existing marker shape is untouched...
    assert two_sum["cells"][today_key] == "first"
    # ...and the new field carries the full detail for the same day.
    assert two_sum["cell_events"][today_key] == {
        "event_type": "solve",
        "success": True,
        "time_minutes": 18,
        "hints_used": 2,
    }


def test_matrix_attaches_mistakes_to_matching_quest_id_only(tmp_path):
    """A mistake logged against one quest_id shows up on that problem's row and on
    its pattern's pattern-wide list, but not on a sibling problem or another pattern."""
    db_path = tmp_path / "mistakes.db"
    with SyncDatabase(db_path) as db:
        db.add_mistake(
            user_id="default",
            quest_id="arrays_hashing_two_sum",
            pattern_id="arrays_hashing",
            mistake_type="off_by_one",
            description="desc",
            lesson_learned="lesson",
        )
        matrix = get_practice_matrix(db, window_days=7, source="fast_track")

    all_rows = [p for pat in matrix["patterns"] for p in pat["problems"]]
    two_sum = next(r for r in all_rows if r["name"].lower().startswith("two sum"))
    assert two_sum["mistakes"] == [
        {
            "mistake_type": "off_by_one",
            "description": "desc",
            "lesson_learned": "lesson",
            "recurrence_count": 1,
        }
    ]
    sibling = next(r for r in all_rows if r["name"].lower().startswith("group anagrams"))
    assert sibling["mistakes"] == []

    arrays = next(p for p in matrix["patterns"] if p["pattern"] == "arrays_hashing")
    assert arrays["mistakes"] == two_sum["mistakes"]
    two_pointers = next(p for p in matrix["patterns"] if p["pattern"] == "two_pointers")
    assert two_pointers["mistakes"] == []


def test_matrix_calls_get_pattern_mistakes_once_per_pattern_not_per_problem(
    tmp_path, monkeypatch
):
    """Regression guard for the exact N+1 the design doc calls out (§6/§7): must be
    called once per distinct pattern, never once per problem."""
    db_path = tmp_path / "callcount.db"
    with SyncDatabase(db_path) as db:
        calls: list[str] = []
        original = SyncDatabase.get_pattern_mistakes

        def counting(self, user_id, pattern_id):
            calls.append(pattern_id)
            return original(self, user_id, pattern_id)

        monkeypatch.setattr(SyncDatabase, "get_pattern_mistakes", counting)

        matrix = get_practice_matrix(db, window_days=7, source="fast_track")

    distinct_patterns = {pat["pattern"] for pat in matrix["patterns"]}
    total_problems = sum(len(pat["problems"]) for pat in matrix["patterns"])
    assert len(calls) == len(distinct_patterns)
    assert len(calls) < total_problems
    assert sorted(calls) == sorted(distinct_patterns)


def test_matrix_pattern_concept_notes_capped_and_sorted_recent_first(tmp_path):
    """Concept notes are capped at 6 and ordered most-recently-taught first — some
    patterns accumulate many near-duplicate concept names (design doc §2/§5)."""
    db_path = tmp_path / "concepts.db"
    with SyncDatabase(db_path) as db:
        base = datetime(2026, 1, 1)
        for i in range(8):
            db.upsert_concept_understanding(
                ConceptUnderstanding(
                    id=f"default_arrays_hashing_concept_{i}",
                    user_id="default",
                    pattern_id="arrays_hashing",
                    concept=f"concept_{i}",
                    understood=True,
                    taught_at=base + timedelta(days=i),
                    notes=f"note {i}",
                )
            )
        matrix = get_practice_matrix(db, window_days=7, source="fast_track")

    arrays = next(p for p in matrix["patterns"] if p["pattern"] == "arrays_hashing")
    assert arrays["concept_notes_total"] == 8
    assert len(arrays["concept_notes"]) == 6
    assert arrays["concept_notes"][0]["concept"] == "concept_7"  # most recent first
    assert arrays["concept_notes"][-1]["concept"] == "concept_2"  # 6 shown: 7..2


def test_matrix_pattern_struggling_concepts_grouped_and_fetched_once(
    tmp_path, monkeypatch
):
    """get_struggling_concepts is called exactly once for the whole matrix build (it
    already returns every pattern's data in one query), and results are grouped by
    pattern_id so they land on the right pattern only."""
    db_path = tmp_path / "struggling.db"
    with SyncDatabase(db_path) as db:
        db.upsert_concept_understanding(
            ConceptUnderstanding(
                id="default_trees_concept_x",
                user_id="default",
                pattern_id="trees",
                concept="concept_x",
                understood=False,
            )
        )
        calls: list[str] = []
        original = SyncDatabase.get_struggling_concepts

        def counting(self, user_id):
            calls.append(user_id)
            return original(self, user_id)

        monkeypatch.setattr(SyncDatabase, "get_struggling_concepts", counting)

        matrix = get_practice_matrix(db, window_days=7, source="fast_track")

    assert calls == ["default"]
    trees = next(p for p in matrix["patterns"] if p["pattern"] == "trees")
    assert any(c["concept"] == "concept_x" for c in trees["struggling_concepts"])
    arrays = next(p for p in matrix["patterns"] if p["pattern"] == "arrays_hashing")
    assert arrays["struggling_concepts"] == []
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/web/test_practice_matrix.py -v`
Expected: the 5 new tests FAIL (`KeyError: 'cell_events'` / `KeyError: 'mistakes'` / `KeyError: 'concept_notes_total'` / `KeyError: 'struggling_concepts'`); the pre-existing 4 tests still PASS.

- [ ] **Step 3: Implement — replace `get_practice_matrix` and add three helpers**

In `dsa_coach/web/data.py`, insert the following three functions immediately **before** `get_practice_matrix` (i.e. right after `get_review_queue` and before the `def get_practice_matrix(` line):

```python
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
    noted.sort(key=lambda c: c.taught_at or c.diagnosed_at or datetime.min, reverse=True)
    shown = [
        {"concept": c.concept, "notes": c.notes, "understood": c.understood}
        for c in noted[:cap]
    ]
    return shown, len(noted)
```

Then replace the entire existing `get_practice_matrix` function (currently `dsa_coach/web/data.py:471-560`) with:

```python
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
```

No import changes are needed — `defaultdict`, `date`, `datetime`, `timedelta` are already imported at the top of `dsa_coach/web/data.py`.

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/web/test_practice_matrix.py -v`
Expected: all tests PASS (the 4 pre-existing tests plus the 5 new ones — 9 total).

- [ ] **Step 5: Commit**

```bash
git add dsa_coach/web/data.py tests/web/test_practice_matrix.py
git commit -m "feat: expose per-day event facts and mistakes/concept data on the practice matrix"
```

---

## Task 2: Pure tooltip HTML builders (`dsa_coach/web/matrix_tooltips.py`)

**Files:**
- Create: `dsa_coach/web/matrix_tooltips.py`
- Test: `tests/web/test_matrix_tooltips.py`

`dashboard.py` is already 908 lines (well over the project's ~400-line guideline). This is new, distinctly-scoped, pure-function logic (build HTML strings — no `streamlit` calls, no I/O), so it gets its own small module instead of growing `dashboard.py` further. Being pure functions, they're testable directly with plain pytest — no Streamlit mocking needed.

- [ ] **Step 1: Write the failing tests**

Create `tests/web/test_matrix_tooltips.py`:

```python
"""Tests for pure HTML tooltip builders behind the Practice Matrix hover feature.

These are plain string-building functions (no streamlit calls), so no Streamlit
mocking is needed here — see tests/web/test_dashboard.py for the wiring/integration
tests that check these are actually called from the matrix renderer.
"""

from __future__ import annotations

from dsa_coach.web.matrix_tooltips import (
    event_cell_tooltip_html,
    mistake_lines_html,
    pattern_tooltip_html,
)


def test_mistake_lines_html_escapes_angle_brackets():
    """Regression test: real mistake descriptions in coach.db contain literal '<'/'>'
    (e.g. code snippets like 'r+i < rows or r+i >= 0'), which must not be interpreted
    as HTML tags inside the unsafe_allow_html-rendered tooltip."""
    mistakes = [
        {
            "mistake_type": "off_by_one",
            "description": "Used OR instead of AND in bounds check: (r+i < rows or r+i >= 0)",
            "lesson_learned": None,
            "recurrence_count": 1,
        }
    ]
    out = mistake_lines_html(mistakes)
    assert "&lt; rows" in out
    assert "&gt;= 0" in out
    # No raw '<'/'>' survives outside of the deliberate <div>/<span>/<br>/<b>/<i> tags
    # this function itself emits.
    stripped = out
    for tag in ("<div>", "</div>", "<br>", '<span class="dsa-tt-lesson">', "</span>"):
        stripped = stripped.replace(tag, "")
    assert "<" not in stripped
    assert ">" not in stripped


def test_mistake_lines_html_shows_lesson_and_recurrence():
    mistakes = [
        {
            "mistake_type": "logic",
            "description": "desc",
            "lesson_learned": "lesson",
            "recurrence_count": 3,
        }
    ]
    out = mistake_lines_html(mistakes)
    assert "[logic] desc" in out
    assert "lesson" in out
    assert "flagged 3x in this pattern" in out


def test_mistake_lines_html_hides_recurrence_note_when_count_is_one():
    mistakes = [
        {
            "mistake_type": "logic",
            "description": "desc",
            "lesson_learned": None,
            "recurrence_count": 1,
        }
    ]
    out = mistake_lines_html(mistakes)
    assert "flagged" not in out


def test_mistake_lines_html_empty_list_returns_empty_string():
    assert mistake_lines_html([]) == ""


def test_event_cell_tooltip_always_shows_hints_only_shows_time_when_present():
    """hints_used is NOT NULL DEFAULT 0 in the schema (0 = clean run, meaningful);
    time_minutes is frequently NULL and must only render when present."""
    event = {
        "event_type": "review",
        "success": True,
        "time_minutes": None,
        "hints_used": 0,
    }
    out = event_cell_tooltip_html(event, [])
    assert "Hints used: 0" in out
    assert "Time:" not in out

    event = {**event, "time_minutes": 12}
    out = event_cell_tooltip_html(event, [])
    assert "Time: 12m" in out


def test_event_cell_tooltip_shows_fail_icon_and_mistakes_section():
    event = {
        "event_type": "review",
        "success": False,
        "time_minutes": None,
        "hints_used": 1,
    }
    mistakes = [
        {
            "mistake_type": "logic",
            "description": "d",
            "lesson_learned": None,
            "recurrence_count": 1,
        }
    ]
    out = event_cell_tooltip_html(event, mistakes)
    assert "\u274c" in out  # fail icon
    assert "Mistakes" in out
    assert "[logic] d" in out


def test_event_cell_tooltip_omits_mistakes_section_when_none():
    event = {
        "event_type": "solve",
        "success": True,
        "time_minutes": None,
        "hints_used": 0,
    }
    out = event_cell_tooltip_html(event, [])
    assert "Mistakes" not in out


def test_pattern_tooltip_html_returns_empty_string_when_nothing_to_show():
    assert pattern_tooltip_html({}) == ""
    assert (
        pattern_tooltip_html(
            {"mistakes": [], "struggling_concepts": [], "concept_notes": []}
        )
        == ""
    )


def test_pattern_tooltip_html_escapes_concept_notes():
    """Regression test: real concept_understanding.notes values also contain literal
    '<'/'>' characters (e.g. complexity comparisons like 'O(n) < O(n^2)')."""
    pat = {
        "mistakes": [],
        "struggling_concepts": [],
        "concept_notes": [
            {
                "concept": "Complexity",
                "notes": "O(n) < O(n^2) for large inputs",
                "understood": True,
            }
        ],
        "concept_notes_total": 1,
    }
    out = pattern_tooltip_html(pat)
    assert "&lt;" in out
    assert "O(n) < O(n^2)" not in out


def test_pattern_tooltip_html_shows_struggling_concepts_and_truncation_hint():
    pat = {
        "mistakes": [],
        "struggling_concepts": [
            {"concept": "recursion base case", "source": "not_understood"},
            {
                "concept": "dp transitions",
                "source": "multiple_explanations",
                "explanation_count": 3,
            },
        ],
        "concept_notes": [{"concept": "c1", "notes": "n1", "understood": True}],
        "concept_notes_total": 4,
    }
    out = pattern_tooltip_html(pat)
    assert "recursion base case" in out
    assert "not yet understood" in out
    assert "explained 3x" in out
    assert "+3 more" in out


def test_pattern_tooltip_html_includes_pattern_wide_mistakes():
    pat = {
        "mistakes": [
            {
                "mistake_type": "logic",
                "description": "pattern-wide issue",
                "lesson_learned": None,
                "recurrence_count": 2,
            }
        ],
        "struggling_concepts": [],
        "concept_notes": [],
    }
    out = pattern_tooltip_html(pat)
    assert "pattern-wide issue" in out
    assert "flagged 2x in this pattern" in out
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/web/test_matrix_tooltips.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'dsa_coach.web.matrix_tooltips'`.

- [ ] **Step 3: Implement `dsa_coach/web/matrix_tooltips.py`**

```python
"""HTML tooltip builders for the Practice Matrix's hover-to-reveal mistakes/notes.

Pure string-building functions — no ``streamlit`` calls, no I/O. See
docs/superpowers/specs/2026-07-06-matrix-mistake-hover-design.md for the full design,
including why the recurrence count below is worded as pattern-scoped rather than
problem-scoped, and why free-text fields are HTML-escaped.
"""

from __future__ import annotations

import html


def mistake_lines_html(mistakes: list[dict]) -> str:
    """Render each trimmed mistake dict as one tooltip line: ``[type] description``.

    Free-text fields are HTML-escaped: real mistake descriptions in this project
    already contain literal ``<``/``>`` characters (e.g. code snippets like
    ``"r+i < rows"``), which would otherwise be parsed as HTML tags inside the
    surrounding ``unsafe_allow_html`` markup and corrupt the tooltip.
    """
    lines = []
    for m in mistakes:
        mtype = html.escape(m["mistake_type"])
        desc = html.escape(m["description"])
        line = f"[{mtype}] {desc}"
        if m.get("lesson_learned"):
            lesson = html.escape(m["lesson_learned"])
            line += f'<br><span class="dsa-tt-lesson">\u2192 {lesson}</span>'
        if m.get("recurrence_count", 1) > 1:
            # Pattern-scoped, not problem-scoped: the `mistakes` table dedups by
            # (pattern_id, mistake_type), not quest_id, so this count can include
            # occurrences on other problems in the same pattern. See design doc §2.
            line += f' <i>(flagged {m["recurrence_count"]}x in this pattern)</i>'
        lines.append(f"<div>{line}</div>")
    return "".join(lines)


def event_cell_tooltip_html(event: dict, mistakes: list[dict]) -> str:
    """Tooltip content for one event-cell: that day's facts + this problem's mistakes."""
    icon = "\u2705" if event["success"] else "\u274c"
    label = "Solve" if event["event_type"] == "solve" else "Review"
    header = f"<div><b>{label}</b> {icon}</div>"
    # hints_used is NOT NULL DEFAULT 0 in the schema, so 0 is a real "clean run"
    # signal and is always shown; time_minutes is frequently NULL and only shown
    # when present.
    hints_line = f"<div>Hints used: {event['hints_used']}</div>"
    time_line = (
        f"<div>Time: {event['time_minutes']}m</div>"
        if event.get("time_minutes") is not None
        else ""
    )
    mistake_lines = mistake_lines_html(mistakes)
    mistake_block = (
        f'<div class="dsa-tt-mistake"><b>Mistakes</b></div>{mistake_lines}'
        if mistake_lines
        else ""
    )
    return (
        f'<span class="dsa-tt-box">{header}{hints_line}{time_line}{mistake_block}</span>'
    )


def pattern_tooltip_html(pat: dict) -> str:
    """Tooltip content for a pattern header: pattern-wide mistakes, struggling
    concepts, and concept notes. Returns "" when there's nothing to show, so the
    caller can skip wrapping the header in a hover trigger entirely.
    """
    sections: list[str] = []

    mistake_lines = mistake_lines_html(pat.get("mistakes", []))
    if mistake_lines:
        sections.append(f"<div><b>Mistakes</b></div>{mistake_lines}")

    struggling = pat.get("struggling_concepts", [])
    if struggling:
        lines = []
        for c in struggling:
            concept = html.escape(c["concept"])
            why = (
                f"explained {c.get('explanation_count', 2)}x"
                if c.get("source") == "multiple_explanations"
                else "not yet understood"
            )
            lines.append(f"<div>{concept} \u2014 <i>{why}</i></div>")
        sections.append(
            '<div class="dsa-tt-mistake"><b>Struggling concepts</b></div>'
            + "".join(lines)
        )

    notes = pat.get("concept_notes", [])
    if notes:
        lines = []
        for c in notes:
            icon = "\u2705" if c["understood"] else "\u26a0\ufe0f"
            concept = html.escape(c["concept"])
            note_text = html.escape(c["notes"])
            lines.append(f"<div>{icon} <b>{concept}</b>: {note_text}</div>")
        extra = pat.get("concept_notes_total", len(notes)) - len(notes)
        if extra > 0:
            lines.append(f"<div><i>+{extra} more</i></div>")
        sections.append(
            '<div class="dsa-tt-mistake"><b>Concept notes</b></div>' + "".join(lines)
        )

    if not sections:
        return ""
    return f'<span class="dsa-tt-box">{"".join(sections)}</span>'


TOOLTIP_CSS = """<style>
.dsa-tt { position: relative; cursor: help; }
.dsa-tt .dsa-tt-box {
    visibility: hidden;
    opacity: 0;
    position: absolute;
    top: 125%;
    left: 0;
    z-index: 50;
    width: 260px;
    max-width: 60vw;
    background: #1c1f26;
    color: #e8e8e8;
    border: 1px solid #3a3f4a;
    border-radius: 6px;
    padding: 8px 10px;
    font-size: 0.72rem;
    line-height: 1.45;
    text-align: left;
    white-space: normal;
    box-shadow: 0 2px 10px rgba(0,0,0,0.35);
    transition: opacity 0.12s ease;
    pointer-events: none;
}
.dsa-tt:hover .dsa-tt-box, .dsa-tt:focus .dsa-tt-box { visibility: visible; opacity: 1; }
.dsa-tt-box b { color: #fff; }
.dsa-tt-mistake { margin-top: 4px; padding-top: 4px; border-top: 1px solid rgba(255,255,255,0.15); }
.dsa-tt-lesson { color: #b8d9ff; }
</style>
"""
```

Notes on two details verified during design (see spec §4/§5 for the full reasoning,
kept out of the code comments to avoid bloat):
- `top: 125%` anchors the tooltip **below** the trigger, not above — the matrix's
  horizontal scroll wrapper has `overflow-x: auto`, which forces `overflow-y` to
  compute as `auto` too, so a tooltip popping upward from a row near the top of a
  pattern's table could get clipped against the scroll container's top edge.
- `pointer-events: none` on `.dsa-tt-box` stops the tooltip itself from intercepting
  mouse events, so it can't flicker if the cursor crosses over it while moving away
  from the trigger glyph.

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/web/test_matrix_tooltips.py -v`
Expected: all 11 tests PASS.

- [ ] **Step 5: Commit**

```bash
git add dsa_coach/web/matrix_tooltips.py tests/web/test_matrix_tooltips.py
git commit -m "feat: add pure HTML tooltip builders for the practice matrix hover"
```

---

## Task 3: Wire tooltips into the matrix renderer (`dashboard.py`)

**Files:**
- Modify: `dsa_coach/web/dashboard.py` (`_problem_row_html`, `_pattern_summary_html`, `render_practice_matrix`)
- Test: `tests/web/test_dashboard.py`

- [ ] **Step 1: Write the failing tests**

Append to `tests/web/test_dashboard.py`:

```python
def test_render_practice_matrix_shows_event_cell_tooltip_on_hover(monkeypatch):
    """A day-cell with event data wraps its glyph in a hover trigger carrying that
    day's facts and the problem's mistakes."""
    fake_st = FakeStreamlit()
    monkeypatch.setattr(dashboard, "st", fake_st)

    data = _sample_dashboard_data()
    data["matrix"] = {
        "days": ["2026-05-29"],
        "patterns": [
            {
                "pattern": "two_pointers",
                "pattern_name": "Two Pointers",
                "done": 1,
                "total": 1,
                "mistakes": [],
                "concept_notes": [],
                "concept_notes_total": 0,
                "struggling_concepts": [],
                "problems": [
                    {
                        "name": "Two Sum II",
                        "status": "ok",
                        "first_solved": "2026-05-29",
                        "cells": {"2026-05-29": "first"},
                        "cell_events": {
                            "2026-05-29": {
                                "event_type": "solve",
                                "success": True,
                                "time_minutes": 15,
                                "hints_used": 0,
                            }
                        },
                        "mistakes": [
                            {
                                "mistake_type": "logic",
                                "description": "picked wrong pointer",
                                "lesson_learned": None,
                                "recurrence_count": 1,
                            }
                        ],
                    }
                ],
            }
        ],
    }

    dashboard.render_practice_matrix(data)

    blob = " ".join(fake_st.markdown_calls)
    assert 'class="dsa-tt"' in blob
    assert "Hints used: 0" in blob
    assert "Time: 15m" in blob
    assert "picked wrong pointer" in blob


def test_render_practice_matrix_pattern_header_hover_shows_mistakes_and_notes(
    monkeypatch,
):
    fake_st = FakeStreamlit()
    monkeypatch.setattr(dashboard, "st", fake_st)

    data = _sample_dashboard_data()
    data["matrix"] = {
        "days": ["2026-05-29"],
        "patterns": [
            {
                "pattern": "two_pointers",
                "pattern_name": "Two Pointers",
                "done": 1,
                "total": 1,
                "mistakes": [
                    {
                        "mistake_type": "logic",
                        "description": "pattern-wide issue",
                        "lesson_learned": None,
                        "recurrence_count": 2,
                    }
                ],
                "concept_notes": [
                    {
                        "concept": "two pointer setup",
                        "notes": "good grasp",
                        "understood": True,
                    }
                ],
                "concept_notes_total": 1,
                "struggling_concepts": [],
                "problems": [
                    {
                        "name": "Two Sum II",
                        "status": "ok",
                        "first_solved": "2026-05-29",
                        "cells": {},
                        "cell_events": {},
                        "mistakes": [],
                    }
                ],
            }
        ],
    }

    dashboard.render_practice_matrix(data)

    blob = " ".join(fake_st.markdown_calls)
    assert "pattern-wide issue" in blob
    assert "flagged 2x in this pattern" in blob
    assert "two pointer setup" in blob


def test_render_practice_matrix_no_new_data_has_no_tooltip_markup(monkeypatch):
    """Backward compatibility: fixtures without the new fields (cell_events,
    mistakes, concept_notes, struggling_concepts — as in _sample_dashboard_data())
    render exactly as before, with no tooltip wrapper anywhere."""
    fake_st = FakeStreamlit()
    monkeypatch.setattr(dashboard, "st", fake_st)

    dashboard.render_practice_matrix(_sample_dashboard_data())

    blob = " ".join(fake_st.markdown_calls)
    assert 'class="dsa-tt"' not in blob
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/web/test_dashboard.py -v -k practice_matrix`
Expected: the 2 new hover tests FAIL (no `dsa-tt` markup present yet); the backward-compatibility test and all pre-existing matrix tests already PASS (nothing has changed yet).

- [ ] **Step 3: Implement — wire tooltips into `dashboard.py`**

Add the import near the top of `dsa_coach/web/dashboard.py`, alongside the existing `dsa_coach.web` imports:

```python
from dsa_coach.web.matrix_tooltips import event_cell_tooltip_html, pattern_tooltip_html
```

In `_problem_row_html` (currently `dsa_coach/web/dashboard.py:341-398`), replace the day-cell loop:

```python
    day_tds: list[str] = []
    for d in days:
        col_bg = _column_bg(d, today_key, pal)
        if d in prob["cells"]:
            glyph = _CELL_GLYPH.get(prob["cells"][d], "")
            day_tds.append(
                f'<td style="{td}{day_w}{col_bg}text-align:center;font-size:0.88rem">{glyph}</td>'
            )
        elif next_rev_key and d == next_rev_key:
```

with:

```python
    day_tds: list[str] = []
    for d in days:
        col_bg = _column_bg(d, today_key, pal)
        if d in prob["cells"]:
            glyph = _CELL_GLYPH.get(prob["cells"][d], "")
            event = prob.get("cell_events", {}).get(d)
            cell_inner = (
                f'<span class="dsa-tt">{glyph}'
                f'{event_cell_tooltip_html(event, prob.get("mistakes", []))}</span>'
                if event
                else glyph
            )
            day_tds.append(
                f'<td style="{td}{day_w}{col_bg}text-align:center;font-size:0.88rem">{cell_inner}</td>'
            )
        elif next_rev_key and d == next_rev_key:
```

(The rest of `_problem_row_html` is unchanged.)

In `_pattern_summary_html` (currently `dsa_coach/web/dashboard.py:312-338`), replace the `return` statement:

```python
    return (
        f'<summary style="background:{pal["pat_bg"]};padding:4px 8px;cursor:pointer;'
        f"font-weight:bold;font-size:0.84rem;border-bottom:1px solid {pal['border']};"
        'list-style-position:inside;user-select:none">'
        f"{pat['pattern_name']}{count_html}</summary>"
    )
```

with:

```python
    tooltip = pattern_tooltip_html(pat)
    trigger_open = '<span class="dsa-tt">' if tooltip else ""
    trigger_close = "</span>" if tooltip else ""
    return (
        f'<summary style="background:{pal["pat_bg"]};padding:4px 8px;cursor:pointer;'
        f"font-weight:bold;font-size:0.84rem;border-bottom:1px solid {pal['border']};"
        'list-style-position:inside;user-select:none">'
        f"{trigger_open}{pat['pattern_name']}{count_html}{tooltip}{trigger_close}"
        "</summary>"
    )
```

Finally, in `render_practice_matrix` (currently `dsa_coach/web/dashboard.py:401-532`), find the final HTML assembly:

```python
    html = (
        '<div style="overflow-x:auto;margin-top:0.5rem">'
        f'<div style="min-width:{min_w}px">'
        + header_table
        + "".join(pattern_blocks)
        + "</div></div>"
    )
    st.markdown(html, unsafe_allow_html=True)
```

and replace it with (note the CSS import needs adding too):

```python
    matrix_html = (
        '<div style="overflow-x:auto;margin-top:0.5rem">'
        f'<div style="min-width:{min_w}px">'
        + header_table
        + "".join(pattern_blocks)
        + "</div></div>"
    )
    st.markdown(TOOLTIP_CSS + matrix_html, unsafe_allow_html=True)
```

and update the import line added earlier to also bring in `TOOLTIP_CSS`:

```python
from dsa_coach.web.matrix_tooltips import (
    TOOLTIP_CSS,
    event_cell_tooltip_html,
    pattern_tooltip_html,
)
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/web/test_dashboard.py -v`
Expected: all tests in the file PASS, including the 3 new ones and every pre-existing matrix test (`test_render_practice_matrix_emits_markdown`, `test_render_practice_matrix_wraps_each_pattern_in_open_details`, `test_render_practice_matrix_highlights_today_and_future_columns`, `test_matrix_colgroup_has_no_flex_column`, etc.).

- [ ] **Step 5: Commit**

```bash
git add dsa_coach/web/dashboard.py tests/web/test_dashboard.py
git commit -m "feat: hover the practice matrix to see mistakes, event facts, and concept notes"
```

---

## Task 4: Full regression pass

**Files:** none (verification only)

- [ ] **Step 1: Run the full test suite**

Run: `pytest`
Expected: all tests PASS (no regressions in any other module); integration tests marked `@pytest.mark.integration` and `tests/harness/` remain skipped/ignored as usual.

- [ ] **Step 2: Lint, format, and type-check**

Run: `ruff check . --fix && ruff format . && mypy dsa_coach/`
Expected: no errors. If `ruff format` reformats any of the three files touched in this plan, review the diff (should be whitespace-only) and re-run `pytest` once more.

- [ ] **Step 3: Manual smoke test**

Run: `python coach.py dashboard`
Expected: dashboard opens; Practice Matrix tab renders exactly as before (glyphs, colors, pattern collapse/expand, done/total badges). Hover over a colored day-box on a problem that has real mistakes logged in `coach.db` (e.g. `trie_implement`, `design_lru_cache`, or `intervals_non_overlapping` — all have mistakes today) and confirm a tooltip appears below the box showing the day's facts and the mistake description/lesson. Hover over a pattern header (e.g. "Trie") and confirm pattern-wide info appears. Confirm nothing looks broken on both light and dark Streamlit themes.

- [ ] **Step 4: Commit (if Steps 1-2 required any fixes)**

Only run this if `ruff --fix`/`ruff format`/manual fixes changed anything beyond what Task 1-3 already committed:

```bash
git add -A
git commit -m "chore: lint/format fixes after practice matrix hover feature"
```

---

## Self-Review Notes (for whoever executes this plan)

- **Spec coverage:** §3 → Task 1 (`cell_events`, per-problem `mistakes`); §5 → Task 1 (pattern-level `mistakes`/`concept_notes`/`struggling_concepts`) + Task 3 (pattern-header wiring); §4 → Task 3 (event-cell wiring); §4/§5 escaping + wording → Task 2; §6 performance/call-count → Task 1's dedicated call-count tests; §7 testing → covered across Tasks 1-3; §8 known gaps → informational only, no task needed (nothing to implement); §9 rollout → Task 4.
- **Type consistency check:** `cell_events` dict shape (`event_type`, `success`, `time_minutes`, `hints_used`) is identical everywhere it's read (Task 1's data layer, Task 2's `event_cell_tooltip_html`, Task 3's test fixtures). `mistakes` dict shape (`mistake_type`, `description`, `lesson_learned`, `recurrence_count`) is identical across `_trim_mistake`, `mistake_lines_html`, and every test fixture. `concept_notes` dict shape (`concept`, `notes`, `understood`) matches between `_recent_concept_notes` and `pattern_tooltip_html`.
