# Explicit Review-Date Override Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Let the student explicitly control when a quest's next spaced-repetition review lands — either while recording a completed review, or independently without doing a review right now — while the automatic interview-aware cadence stays the default when no override is given.

**Architecture:** Two tool-level changes in `dsa_coach/tools/progress_review.py` (a new optional param on `record_review`, plus a new `reschedule_review` tool) backed by one new pure domain helper (`anchor_relative_interval`). A small, independent addition injects today's date into the LLM's dynamic context, since no literal date is currently exposed to the model anywhere.

**Tech Stack:** Python 3.11+, pytest (`asyncio_mode = "auto"`), Pydantic, aiosqlite (via the existing `Database`/`SyncDatabase` classes) — no new dependencies.

## Global Constraints

- No SQLite schema changes — `QuestCompletion.next_review_in` keeps its existing meaning.
- `next_review_in_days` (the new user-facing parameter, on both tools) is always relative to **today**, never to the DB's anchor (`last_reviewed`/`completed_at`), which may be in the past.
- Explicit overrides never emit a practice event unless a review actually happened (`record_review` still logs one; `reschedule_review` must not).
- Backward compatible: every new parameter is optional or additive; no existing call site changes behavior.
- Ruff (88-char lines, double quotes), mypy clean, `asyncio_mode = "auto"` — follow existing file conventions exactly (docstring style, `:param` blocks, `ToolResult` usage).
- Tool descriptions are the **only** thing the LLM sees about a tool besides parameter names/types (per-parameter descriptions are not emitted by `registry.py`) — any usage guidance for a new/changed parameter must live in the tool's top-level `description` string, not just its docstring.
- TDD: write the failing test before the implementation, for every task below.

---

### Task 1: `anchor_relative_interval` pure helper

**Files:**
- Modify: `dsa_coach/domain/review_scheduling.py:71` (end of file — append after `next_review_interval`)
- Test: `tests/domain/test_review_scheduling.py`

**Interfaces:**
- Produces: `anchor_relative_interval(days_from_today: int, anchor: date, today: date) -> int` — used by Task 4's `reschedule_review`.

- [ ] **Step 1: Write the failing tests**

Add to the end of `tests/domain/test_review_scheduling.py` (and add `anchor_relative_interval` to the existing import block at the top, so it reads `from dsa_coach.domain.review_scheduling import (\n    anchor_relative_interval,\n    distribute_first_pass,\n    next_review_interval,\n)`):

```python
def test_anchor_relative_interval_anchor_is_today_passes_through():
    today = date(2026, 6, 8)
    assert anchor_relative_interval(1, anchor=today, today=today) == 1
    assert anchor_relative_interval(4, anchor=today, today=today) == 4


def test_anchor_relative_interval_anchor_in_the_past_adds_makeup_days():
    # Anchor 3 days ago (already overdue) -> pushing to "1 day from today"
    # must land on today + 1, so the stored interval absorbs the 3 make-up days.
    anchor = date(2026, 6, 5)
    today = date(2026, 6, 8)
    assert anchor_relative_interval(1, anchor=anchor, today=today) == 4


def test_anchor_relative_interval_zero_offset_means_due_today():
    anchor = date(2026, 6, 5)
    today = date(2026, 6, 8)
    assert anchor_relative_interval(0, anchor=anchor, today=today) == 3
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/domain/test_review_scheduling.py -v`
Expected: 3 new tests FAIL with `ImportError: cannot import name 'anchor_relative_interval'`.

- [ ] **Step 3: Implement the helper**

Append to `dsa_coach/domain/review_scheduling.py` (after the final line of `next_review_interval`, i.e. after `return interval if interval <= days_to_deadline else normal  # graduate, don't clamp`):

```python


def anchor_relative_interval(days_from_today: int, anchor: date, today: date) -> int:
    """Convert a caller-facing "N days from today" into the DB's anchor-relative
    ``next_review_in`` value (anchor = ``last_reviewed`` or ``completed_at``).

    ``QuestCompletion.next_review_in`` is always counted from the most recent
    touch (the anchor), which may be in the past for an overdue item. Callers
    that want "review this again in N days from *today*" (not from the
    anchor) need this conversion so the due-date formula
    (``anchor + next_review_in`` days) lands on ``today + days_from_today``.
    """
    return (today - anchor).days + days_from_today
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/domain/test_review_scheduling.py -v`
Expected: all tests PASS (3 new + 7 pre-existing).

- [ ] **Step 5: Commit**

```bash
git add dsa_coach/domain/review_scheduling.py tests/domain/test_review_scheduling.py
git commit -m "Add anchor_relative_interval pure helper for explicit review scheduling"
```

---

### Task 2: Inject today's date into the LLM's dynamic context

**Files:**
- Modify: `dsa_coach/ai/student_context.py:29-30` (insert new function), `:358` (wire into `build_student_context`)
- Test: `tests/ai/test_student_context_v2.py`

**Interfaces:**
- Produces: `_format_today_line(today: date | None = None) -> str` — internal to `student_context.py`, not consumed elsewhere.

- [ ] **Step 1: Write the failing tests**

Add `_format_today_line` to the existing import block at the top of `tests/ai/test_student_context_v2.py` (currently `from dsa_coach.ai.student_context import (\n    _compute_interview_mode,\n    _compute_scaffolding_tier,\n)` — add it alphabetically):

```python
from dsa_coach.ai.student_context import (
    _compute_interview_mode,
    _compute_scaffolding_tier,
    _format_today_line,
)
```

Add these tests after the `_compute_scaffolding_tier` block (e.g. right before the `# --- _compute_interview_mode ---` comment):

```python
# --- _format_today_line ---


def test_today_line_uses_injected_date():
    line = _format_today_line(today=date(2026, 7, 16))
    assert line == "Today: 2026-07-16 (Thursday)"


def test_today_line_is_a_single_line():
    line = _format_today_line(today=date(2026, 1, 1))
    assert "\n" not in line
```

Add this test after `test_build_student_context_omits_computed_lines_when_v2_disabled` (proves the line is present regardless of the v2 toggle, unlike the computed scaffolding/interview lines):

```python
@pytest.mark.asyncio
async def test_build_student_context_always_includes_today_line(monkeypatch):
    monkeypatch.delenv("COACH_PROMPT_V2", raising=False)
    monkeypatch.setattr(
        student_context_mod, "_compute_slice_progress", _fake_slice_progress
    )
    context = await student_context_mod.build_student_context(_FakeDB(), "u1")
    assert "Today: " in context
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/ai/test_student_context_v2.py -v`
Expected: the 2 new unit tests FAIL with `ImportError`; the new `build_student_context` test FAILs on `assert "Today: " in context`.

- [ ] **Step 3: Implement `_format_today_line` and wire it in**

In `dsa_coach/ai/student_context.py`, insert this function after `_prompt_v2_enabled()` (i.e. after its closing `}` on the line before `def _format_mastery_snapshot`):

```python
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
```

Then, in `build_student_context()`, find the context string assignment:

```python
    # Build the context string
    context = f"""
## YOUR STUDENT: {profile.name}
```

Change it to:

```python
    # Build the context string
    context = f"""
{_format_today_line()}

## YOUR STUDENT: {profile.name}
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/ai/test_student_context_v2.py -v`
Expected: all tests PASS.

- [ ] **Step 5: Commit**

```bash
git add dsa_coach/ai/student_context.py tests/ai/test_student_context_v2.py
git commit -m "Inject today's date into the agent's dynamic context"
```

---

### Task 3: `record_review` explicit override

**Files:**
- Modify: `dsa_coach/tools/progress_review.py:112-213` (the `record_review` tool)
- Test: `tests/tools/test_record_review_cadence.py`

**Interfaces:**
- Consumes: nothing new from other tasks.
- Produces: `record_review(..., next_review_in_days: int | None = None)` — the new keyword is purely additive; existing callers are unaffected.

- [ ] **Step 1: Write the failing tests**

Append to `tests/tools/test_record_review_cadence.py`:

```python
@pytest.mark.asyncio
async def test_record_review_explicit_override_bypasses_normal_cadence(
    test_db: Database,
):
    await _seed(test_db)
    result = await record_review(
        db=test_db,
        quest_id="arrays_hashing_two_sum",
        success=True,
        next_review_in_days=4,
    )
    assert result.success
    # Normal cadence for a first review would be REVIEW_INTERVALS[1] = 3, not 4.
    assert result.data["next_review_in_days"] == 4


@pytest.mark.asyncio
async def test_record_review_explicit_override_wins_even_on_failure(
    test_db: Database,
):
    await _seed(test_db)
    result = await record_review(
        db=test_db,
        quest_id="arrays_hashing_two_sum",
        success=False,
        next_review_in_days=4,
    )
    assert result.success
    # Without the override, a failed review would force next_review_in_days == 1.
    assert result.data["next_review_in_days"] == 4


@pytest.mark.asyncio
async def test_record_review_rejects_negative_override_without_writing(
    test_db: Database,
):
    await _seed(test_db)
    result = await record_review(
        db=test_db,
        quest_id="arrays_hashing_two_sum",
        next_review_in_days=-1,
    )
    assert result.success is False
    assert "next_review_in_days" in result.error

    completion = await test_db.get_quest_completion(
        "default", "arrays_hashing_two_sum"
    )
    assert completion.review_count == 0
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/tools/test_record_review_cadence.py -v`
Expected: 3 new tests FAIL — the first two because `next_review_in_days` isn't a real override yet (cadence values 3/1 instead of 4), the third with `TypeError: record_review() got an unexpected keyword argument 'next_review_in_days'`.

- [ ] **Step 3: Implement the override**

In `dsa_coach/tools/progress_review.py`, change the `record_review` signature and body. Current:

```python
async def record_review(
    db: Database,
    quest_id: str,
    success: bool = True,
    hints_used: int = 0,
    user_id: str = "default",
) -> ToolResult:
    """
    Record a spaced repetition review.

    :param quest_id: The quest that was reviewed
    :param success: Whether the review was successful
    :param hints_used: Number of hints used during the review (0 = clean review)
    :return: Updated review schedule
    """
    quest_id = _resolve_canonical_quest_id(quest_id)

    completion = await db.get_quest_completion(user_id, quest_id)
    if not completion:
        return ToolResult(
            success=False,
            error=f"Quest '{quest_id}' not found in completions",
        )

    completion.review_count += 1
    completion.last_reviewed = datetime.now()

    # Interview-aware cadence: compressed + deadline-capped during the run-up,
    # normal spaced repetition otherwise (incl. when no interview date is set).
    deadline = await _resolve_review_deadline(db, user_id)
    completion.next_review_in = next_review_interval(
        review_count=completion.review_count,
        success=success,
        today=datetime.now().date(),
        deadline=deadline,
    )

    await db.upsert_quest_completion(completion)
```

Replace with:

```python
async def record_review(
    db: Database,
    quest_id: str,
    success: bool = True,
    hints_used: int = 0,
    user_id: str = "default",
    next_review_in_days: int | None = None,
) -> ToolResult:
    """
    Record a spaced repetition review.

    :param quest_id: The quest that was reviewed
    :param success: Whether the review was successful
    :param hints_used: Number of hints used during the review (0 = clean review)
    :param next_review_in_days: Explicit override for when to review this again
        (days from today, e.g. 1 for "tomorrow"). Skips the automatic
        interview-aware cadence entirely - only set this when the student
        explicitly asks for specific timing, not for a normal review.
    :return: Updated review schedule
    """
    if next_review_in_days is not None and next_review_in_days < 0:
        return ToolResult(
            success=False,
            error="next_review_in_days must be 0 or greater",
        )

    quest_id = _resolve_canonical_quest_id(quest_id)

    completion = await db.get_quest_completion(user_id, quest_id)
    if not completion:
        return ToolResult(
            success=False,
            error=f"Quest '{quest_id}' not found in completions",
        )

    completion.review_count += 1
    completion.last_reviewed = datetime.now()

    if next_review_in_days is not None:
        # Explicit student request wins over the automatic cadence - even on
        # a failed review, where the cadence would otherwise force 1 day.
        completion.next_review_in = next_review_in_days
    else:
        # Interview-aware cadence: compressed + deadline-capped during the run-up,
        # normal spaced repetition otherwise (incl. when no interview date is set).
        deadline = await _resolve_review_deadline(db, user_id)
        completion.next_review_in = next_review_interval(
            review_count=completion.review_count,
            success=success,
            today=datetime.now().date(),
            deadline=deadline,
        )

    await db.upsert_quest_completion(completion)
```

(Everything after `await db.upsert_quest_completion(completion)` — the practice event, pattern-progress recompute, and return `ToolResult` — is unchanged.)

Then update the tool's `description` (the only thing the LLM sees about when/how to use a parameter — its docstring `:param` text is not surfaced to the model). Current:

```python
@tool(
    name="record_review",
    description=(
        "Record a spaced repetition review. Call this immediately after the "
        "student finishes reviewing a due problem - before telling them it's "
        "logged or mentioning the next review date. Saying it's recorded "
        "without calling this tool means nothing was actually saved."
    ),
    category="consolidated",
)
```

Change to:

```python
@tool(
    name="record_review",
    description=(
        "Record a spaced repetition review. Call this immediately after the "
        "student finishes reviewing a due problem - before telling them it's "
        "logged or mentioning the next review date. Saying it's recorded "
        "without calling this tool means nothing was actually saved. By "
        "default the next review date is computed automatically; pass "
        "next_review_in_days (days from today, e.g. 1 for tomorrow) only if "
        "the student explicitly asks for a specific timing instead."
    ),
    category="consolidated",
)
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/tools/test_record_review_cadence.py tests/tools/test_consolidated_regressions.py -v`
Expected: all tests PASS, including the pre-existing `test_record_review_handles_missing_and_spacing_updates` and `test_record_review_tool_description_carries_its_own_call_timing` (the description still contains "call" and "immediately").

- [ ] **Step 5: Commit**

```bash
git add dsa_coach/tools/progress_review.py tests/tools/test_record_review_cadence.py
git commit -m "Let record_review accept an explicit next_review_in_days override"
```

---

### Task 4: New `reschedule_review` tool

**Files:**
- Modify: `dsa_coach/tools/progress_review.py:10` (import), append new tool after `record_review`
- Modify: `dsa_coach/tools/consolidated.py` (re-export)
- Modify: `dsa_coach/agent/workflows.py:74-79` (`UNIVERSAL_TOOLS`)
- Test: `tests/tools/test_reschedule_review.py` (new file)

**Interfaces:**
- Consumes: `anchor_relative_interval` from Task 1 (`dsa_coach.domain.review_scheduling`).
- Produces: `reschedule_review(db, quest_id, next_review_in_days, user_id="default") -> ToolResult` with `data={"quest_id", "next_review_in_days", "next_review_date"}`.

- [ ] **Step 1: Write the failing tests**

Create `tests/tools/test_reschedule_review.py`:

```python
"""Tests for reschedule_review: moving a due date without recording a review."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from pathlib import Path

import pytest
import pytest_asyncio

from dsa_coach.storage.db import Database
from dsa_coach.storage.models import QuestCompletion
from dsa_coach.tools.consolidated import reschedule_review


@pytest_asyncio.fixture
async def test_db(tmp_path: Path):
    db = Database(tmp_path / "test.db")
    await db.connect()
    yield db
    await db.close()


async def _seed(
    db: Database,
    *,
    completed_at: datetime,
    user_id: str = "default",
    quest_id: str = "arrays_hashing_two_sum",
    last_reviewed: datetime | None = None,
    review_count: int = 0,
    next_review_in: int = 1,
) -> None:
    await db.upsert_quest_completion(
        QuestCompletion(
            id=f"{user_id}_{quest_id}",
            user_id=user_id,
            quest_id=quest_id,
            pattern_id="arrays_hashing",
            completed_at=completed_at,
            last_reviewed=last_reviewed,
            review_count=review_count,
            next_review_in=next_review_in,
        )
    )


@pytest.mark.asyncio
async def test_reschedule_review_quest_not_found_returns_error(test_db: Database):
    result = await reschedule_review(
        db=test_db, quest_id="not_real", next_review_in_days=1
    )
    assert result.success is False
    assert "not found in completions" in result.error


@pytest.mark.asyncio
async def test_reschedule_review_never_reviewed_anchors_on_completed_at(
    test_db: Database,
):
    completed_at = datetime.now() - timedelta(days=2)
    await _seed(test_db, completed_at=completed_at, last_reviewed=None)

    result = await reschedule_review(
        db=test_db, quest_id="arrays_hashing_two_sum", next_review_in_days=3
    )

    assert result.success
    expected_date = (date.today() + timedelta(days=3)).isoformat()
    assert result.data["next_review_date"] == expected_date
    assert result.data["next_review_in_days"] == 3

    completion = await test_db.get_quest_completion(
        "default", "arrays_hashing_two_sum"
    )
    due = (completion.last_reviewed or completion.completed_at).date() + timedelta(
        days=completion.next_review_in
    )
    assert due.isoformat() == expected_date


@pytest.mark.asyncio
async def test_reschedule_review_overdue_anchor_still_lands_on_target_date(
    test_db: Database,
):
    # Reviewed 5 days ago with a 1-day interval -> already overdue by 4 days.
    last_reviewed = datetime.now() - timedelta(days=5)
    await _seed(
        test_db,
        completed_at=last_reviewed - timedelta(days=10),
        last_reviewed=last_reviewed,
        review_count=2,
        next_review_in=1,
    )
    before = await test_db.get_quest_completion("default", "arrays_hashing_two_sum")

    result = await reschedule_review(
        db=test_db, quest_id="arrays_hashing_two_sum", next_review_in_days=1
    )

    assert result.success
    expected_date = (date.today() + timedelta(days=1)).isoformat()
    assert result.data["next_review_date"] == expected_date

    after = await test_db.get_quest_completion("default", "arrays_hashing_two_sum")
    # review_count and last_reviewed are untouched - no review happened.
    assert after.review_count == before.review_count == 2
    assert after.last_reviewed == before.last_reviewed
    due = after.last_reviewed.date() + timedelta(days=after.next_review_in)
    assert due.isoformat() == expected_date


@pytest.mark.asyncio
async def test_reschedule_review_rejects_negative_days_without_writing(
    test_db: Database,
):
    await _seed(test_db, completed_at=datetime.now())

    result = await reschedule_review(
        db=test_db, quest_id="arrays_hashing_two_sum", next_review_in_days=-1
    )

    assert result.success is False
    assert "next_review_in_days" in result.error

    completion = await test_db.get_quest_completion(
        "default", "arrays_hashing_two_sum"
    )
    assert completion.next_review_in == 1  # unchanged from seed


@pytest.mark.asyncio
async def test_reschedule_review_does_not_log_a_practice_event(test_db: Database):
    await _seed(test_db, completed_at=datetime.now())

    await reschedule_review(
        db=test_db, quest_id="arrays_hashing_two_sum", next_review_in_days=2
    )

    events = await test_db.get_practice_events("default")
    assert events == []
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/tools/test_reschedule_review.py -v`
Expected: all 5 tests FAIL with `ImportError: cannot import name 'reschedule_review' from 'dsa_coach.tools.consolidated'`.

- [ ] **Step 3: Implement the tool**

In `dsa_coach/tools/progress_review.py`, change the import line (currently `from ..domain.review_scheduling import next_review_interval`) to:

```python
from ..domain.review_scheduling import anchor_relative_interval, next_review_interval
```

Then add this new tool immediately after the end of `record_review` (i.e. right after its final `return ToolResult(...)` block, before the `@tool(name="manage_solution", ...)` definition):

```python
@tool(
    name="reschedule_review",
    description=(
        "Move a quest's next spaced-repetition review to a different number "
        "of days from today (next_review_in_days: 0 = today, 1 = tomorrow, "
        "etc.), WITHOUT recording that a review happened. Use this when the "
        "student wants to push a due or upcoming review earlier or later "
        "(e.g. 'let's do two-sum again tomorrow instead' or 'push this to "
        "next week') - not after they've actually practiced it (use "
        "record_review for that)."
    ),
    category="consolidated",
)
async def reschedule_review(
    db: Database,
    quest_id: str,
    next_review_in_days: int,
    user_id: str = "default",
) -> ToolResult:
    """
    Move a quest's next review date without recording a review.

    :param quest_id: The quest whose review schedule should move
    :param next_review_in_days: Days from today the review should land on
        (0 = today, 1 = tomorrow, etc.)
    :return: The quest's new next-review date
    """
    if next_review_in_days < 0:
        return ToolResult(
            success=False,
            error="next_review_in_days must be 0 or greater",
        )

    quest_id = _resolve_canonical_quest_id(quest_id)

    completion = await db.get_quest_completion(user_id, quest_id)
    if not completion:
        return ToolResult(
            success=False,
            error=f"Quest '{quest_id}' not found in completions",
        )

    today = datetime.now().date()
    anchor = (completion.last_reviewed or completion.completed_at).date()
    completion.next_review_in = anchor_relative_interval(
        next_review_in_days, anchor=anchor, today=today
    )

    await db.upsert_quest_completion(completion)

    next_review_date = today + timedelta(days=next_review_in_days)

    return ToolResult(
        success=True,
        data={
            "quest_id": quest_id,
            "next_review_in_days": next_review_in_days,
            "next_review_date": next_review_date.isoformat(),
        },
        message=(
            f"Next review for {quest_id} moved to "
            f"{next_review_date.isoformat()} ({next_review_in_days} day(s) "
            "from today)."
        ),
    )
```

In `dsa_coach/tools/consolidated.py`, update the `progress_review` import block and `__all__`. Current:

```python
from .progress_review import (
    get_progress_summary,
    manage_solution,
    record_review,
    review_code,
)
```

```python
__all__ = [
    ...
    "get_progress_summary",
    "record_review",
    "manage_solution",
    "review_code",
    "get_curriculum_overview",
]
```

Change to:

```python
from .progress_review import (
    get_progress_summary,
    manage_solution,
    record_review,
    reschedule_review,
    review_code,
)
```

```python
__all__ = [
    ...
    "get_progress_summary",
    "record_review",
    "reschedule_review",
    "manage_solution",
    "review_code",
    "get_curriculum_overview",
]
```

Also update the module docstring at the top of `consolidated.py` (currently `- progress_review.py: get_progress_summary, record_review, manage_solution, review_code`) to:

```python
- progress_review.py: get_progress_summary, record_review, reschedule_review, manage_solution, review_code
```

In `dsa_coach/agent/workflows.py`, add `reschedule_review` to `UNIVERSAL_TOOLS`. Current:

```python
UNIVERSAL_TOOLS: set[str] = {
    "get_dashboard",
    "list_patterns",
    "get_pattern_details",
    "set_curriculum_mode",
}
```

Change to:

```python
UNIVERSAL_TOOLS: set[str] = {
    "get_dashboard",
    "list_patterns",
    "get_pattern_details",
    "set_curriculum_mode",
    "reschedule_review",
}
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/tools/test_reschedule_review.py tests/tools/test_record_review_cadence.py tests/tools/test_consolidated_regressions.py tests/domain/test_review_scheduling.py -v`
Expected: all tests PASS.

- [ ] **Step 5: Commit**

```bash
git add dsa_coach/tools/progress_review.py dsa_coach/tools/consolidated.py dsa_coach/agent/workflows.py tests/tools/test_reschedule_review.py
git commit -m "Add reschedule_review tool for standalone review-date changes"
```

---

### Task 5: Documentation updates

**Files:**
- Modify: `CLAUDE.md:97,101,122,127`
- Modify: `dsa_coach/ai/system_prompt.py:571,588-590`

**Interfaces:** None (docs only — no code consumes these).

- [ ] **Step 1: Update `CLAUDE.md`**

Line 97, change:

```markdown
- **`dsa_coach/tools/`** — Agent-callable functions (13 tools, all async, `category="consolidated"`)
```

to:

```markdown
- **`dsa_coach/tools/`** — Agent-callable functions (14 tools, all async, `category="consolidated"`)
```

Line 101, change:

```markdown
  - `progress_review.py`: 4 tools — `get_progress_summary`, `record_review`, `manage_solution`, `review_code`.
```

to:

```markdown
  - `progress_review.py`: 5 tools — `get_progress_summary`, `record_review`, `reschedule_review`, `manage_solution`, `review_code`.
```

Line 122, change:

```markdown
### Consolidated Tools (13 local + MCP)
```

to:

```markdown
### Consolidated Tools (14 local + MCP)
```

Line 127, change:

```markdown
- **Progress (2)**: `get_progress_summary`, `record_review`
```

to:

```markdown
- **Progress (3)**: `get_progress_summary`, `record_review`, `reschedule_review`
```

- [ ] **Step 2: Update `dsa_coach/ai/system_prompt.py`**

Line 571, change:

```python
You have 13 consolidated workflow tools (+ Obsidian MCP tools when available):
```

to:

```python
You have 14 consolidated workflow tools (+ Obsidian MCP tools when available):
```

Lines 588-590, change:

```python
**Progress (2):**
- `get_progress_summary` - Recent activity, due reviews, weekly stats
- `record_review` - Spaced repetition review completed
```

to:

```python
**Progress (3):**
- `get_progress_summary` - Recent activity, due reviews, weekly stats
- `record_review` - Spaced repetition review completed
- `reschedule_review` - Move next review date without recording a review
```

- [ ] **Step 3: Verify no other stale references were introduced**

Run: `grep -rn "Progress (2)" CLAUDE.md dsa_coach/ai/system_prompt.py`
Expected: no output (both updated).

- [ ] **Step 4: Commit**

```bash
git add CLAUDE.md dsa_coach/ai/system_prompt.py
git commit -m "Document reschedule_review and the record_review override"
```

---

### Task 6: Full verification

**Files:** None (verification only).

- [ ] **Step 1: Run the full test suite**

Run: `pytest`
Expected: all tests pass (integration + harness tests are skipped/ignored by default per `pytest.ini`/config, unchanged from before this work).

- [ ] **Step 2: Lint and format**

Run: `ruff check . --fix && ruff format .`
Expected: no errors; if `ruff format` reformats any of the files touched above, review the diff for correctness, then re-run `pytest` to confirm nothing broke.

- [ ] **Step 3: Type-check**

Run: `mypy dsa_coach/`
Expected: no new errors introduced by this change (pre-existing errors, if any, are out of scope).

- [ ] **Step 4: Smoke-test the CLI still starts**

Run: `python coach.py dashboard --daemon && sleep 3 && python coach.py dashboard --stop`
Expected: dashboard starts and stops cleanly (confirms `dsa_coach/web/dashboard.py` and `data.py` still import fine — unaffected by this change, but this catches accidental import breakage from the `consolidated.py`/`workflows.py` edits).

- [ ] **Step 5: Final commit (only if any of the above steps produced changes)**

```bash
git status
# If ruff/mypy fixes produced changes:
git add -A
git commit -m "Apply lint/format fixes for explicit review-date override"
```
