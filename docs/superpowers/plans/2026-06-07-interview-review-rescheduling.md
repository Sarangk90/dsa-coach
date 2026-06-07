# Interview Review Rescheduling (Phase 1) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans or
> superpowers:subagent-driven-development to implement this plan task-by-task. Steps use
> checkbox (`- [ ]`) syntax for tracking.

**Goal:** Pull all existing spaced-repetition reviews into the Jun 8–20 interview run-up
(curriculum order, even-ish daily first pass) and make future reviews stay in-window with
a compressed, deadline-aware cadence.

**Architecture:** One pure module (`dsa_coach/domain/review_scheduling.py`) holds the
scheduling math, reused by `record_review` (ongoing cadence) and a one-time script
(`scripts/reschedule_reviews.py`). No schema change — reuse `last_reviewed`,
`next_review_in`, `review_count`. The deadline = `interview_date − 9 days`.

**Tech Stack:** Python 3.11+, pytest (`asyncio_mode = "auto"`), aiosqlite, SyncDatabase.

Spec: `docs/superpowers/specs/2026-06-07-interview-review-rescheduling-design.md`

---

## File Structure

- Create: `dsa_coach/domain/review_scheduling.py` — pure scheduling functions.
- Create: `tests/domain/test_review_scheduling.py` — unit tests for the above.
- Modify: `dsa_coach/constants.py` — add `WINDOW_REVIEW_INTERVALS`,
  `INTERVIEW_REVIEW_BUFFER_DAYS`.
- Modify: `dsa_coach/tools/progress_review.py` — `record_review` uses
  `next_review_interval`; add `_resolve_review_deadline` helper.
- Create: `tests/tools/test_record_review_cadence.py` — record_review cadence tests.
- Create: `scripts/reschedule_reviews.py` — one-time reschedule (dry-run default).
- Create: `tests/scripts/test_reschedule_reviews.py` — apply-path test on a temp DB.

---

## Task 1: Constants

**Files:**
- Modify: `dsa_coach/constants.py:10-11`

- [ ] **Step 1: Add the new constants** under the existing `REVIEW_INTERVALS` line.

```python
# Spaced repetition intervals (days)
REVIEW_INTERVALS: list[int] = [1, 3, 7, 14, 30]

# Interview run-up scheduling.
# Compressed cadence used while a problem is still inside the run-up window.
WINDOW_REVIEW_INTERVALS: list[int] = [2, 4, 6]
# Structured reviews must finish this many days before the interview (the review
# "deadline" = interview_date - INTERVIEW_REVIEW_BUFFER_DAYS).
INTERVIEW_REVIEW_BUFFER_DAYS: int = 9
```

- [ ] **Step 2: Verify import** — `python -c "from dsa_coach.constants import WINDOW_REVIEW_INTERVALS, INTERVIEW_REVIEW_BUFFER_DAYS; print(WINDOW_REVIEW_INTERVALS, INTERVIEW_REVIEW_BUFFER_DAYS)"`
  Expected: `[2, 4, 6] 9`

- [ ] **Step 3: Commit** (only if user has asked for commits)

```bash
git add dsa_coach/constants.py
git commit -m "feat: add interview run-up review constants"
```

---

## Task 2: Pure scheduling module

**Files:**
- Create: `dsa_coach/domain/review_scheduling.py`
- Test: `tests/domain/test_review_scheduling.py`

- [ ] **Step 1: Write the failing tests**

```python
"""Unit tests for interview run-up review scheduling."""

from datetime import date

from dsa_coach.domain.review_scheduling import (
    distribute_first_pass,
    next_review_interval,
)


def test_distribute_first_pass_even_counts_and_order():
    quests = [f"q{i}" for i in range(32)]
    plan = distribute_first_pass(quests, start_day=date(2026, 6, 8), n_days=6)
    # every quest scheduled, order preserved (earlier quests on earlier days)
    assert len(plan) == 32
    days = [plan[q] for q in quests]
    assert days == sorted(days)
    # even-ish: counts per day differ by at most 1
    from collections import Counter

    counts = sorted(Counter(days).values())
    assert counts[-1] - counts[0] <= 1
    # earlier days get the remainder (32 = 6*5 + 2 -> 6,6,5,5,5,5)
    assert Counter(days)[date(2026, 6, 8)] == 6
    assert Counter(days)[date(2026, 6, 13)] == 5


def test_distribute_first_pass_empty():
    assert distribute_first_pass([], start_day=date(2026, 6, 8)) == {}


def test_next_review_interval_run_up_progression():
    today, deadline = date(2026, 6, 8), date(2026, 6, 20)
    assert next_review_interval(1, True, today, deadline) == 2
    assert next_review_interval(2, True, today, deadline) == 4
    assert next_review_interval(3, True, today, deadline) == 6
    assert next_review_interval(5, True, today, deadline) == 6


def test_next_review_interval_graduates_instead_of_clamping():
    # 2 days before deadline, the 6-day window interval would overshoot -> graduate.
    today, deadline = date(2026, 6, 18), date(2026, 6, 20)
    # review_count 3 -> window wants 6 > 2 days left -> normal[min(3,4)] = 14
    assert next_review_interval(3, True, today, deadline) == 14


def test_next_review_interval_failure_returns_one_even_at_deadline():
    assert next_review_interval(3, False, date(2026, 6, 8), date(2026, 6, 20)) == 1
    assert next_review_interval(3, False, date(2026, 6, 20), date(2026, 6, 20)) == 1
    assert next_review_interval(3, False, date(2026, 6, 8), None) == 1


def test_next_review_interval_after_deadline_uses_normal():
    today, deadline = date(2026, 6, 21), date(2026, 6, 20)
    assert next_review_interval(1, True, today, deadline) == 3  # REVIEW_INTERVALS[1]
    assert next_review_interval(0, True, today, deadline) == 1  # REVIEW_INTERVALS[0]


def test_next_review_interval_no_deadline_uses_normal():
    today = date(2026, 6, 8)
    assert next_review_interval(2, True, today, None) == 7  # REVIEW_INTERVALS[2]
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/domain/test_review_scheduling.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'dsa_coach.domain.review_scheduling'`

- [ ] **Step 3: Write the module**

```python
"""Pure helpers for interview run-up review scheduling (Phase 1).

No I/O, no DB, no env reads, no printing — safe to unit test in isolation.

Phase 2 will add ``distribute_by_capacity`` (an explicit multi-pass schedule across all
problems with a daily target) alongside ``distribute_first_pass``; the even-fill +
group-split logic here is the reusable primitive.
"""

from __future__ import annotations

from datetime import date, timedelta

from ..constants import REVIEW_INTERVALS, WINDOW_REVIEW_INTERVALS


def distribute_first_pass(
    quest_ids: list[str],
    start_day: date,
    n_days: int = 6,
) -> dict[str, date]:
    """Assign each quest a first-review day, even per day, preserving input order.

    ``quest_ids`` must already be in the desired order (curriculum order, grouped by
    pattern). Days fill to an even target (earlier days take the +1 remainder); a group
    splits across consecutive days only when a day fills. Deterministic.
    """
    if not quest_ids or n_days <= 0:
        return {}
    total = len(quest_ids)
    base, rem = divmod(total, n_days)
    targets = [base + (1 if d < rem else 0) for d in range(n_days)]

    plan: dict[str, date] = {}
    idx = 0
    for d, target in enumerate(targets):
        day = start_day + timedelta(days=d)
        for _ in range(target):
            if idx >= total:
                return plan
            plan[quest_ids[idx]] = day
            idx += 1
    return plan


def next_review_interval(
    review_count: int,
    success: bool,
    today: date,
    deadline: date | None,
) -> int:
    """Days until the next review.

    While ``today < deadline`` the run-up uses a short uniform cadence
    (``WINDOW_REVIEW_INTERVALS``), capped by *graduating* to the normal cadence rather
    than pinning onto the deadline. Falls back to ``REVIEW_INTERVALS`` once the run-up is
    over or no deadline is set. ``review_count`` is the value *after* incrementing for
    this review (matches ``record_review``).
    """
    if not success:
        return 1

    normal = REVIEW_INTERVALS[min(review_count, len(REVIEW_INTERVALS) - 1)]
    if deadline is None or today >= deadline:
        return normal

    days_to_deadline = (deadline - today).days  # >= 1 in this branch
    win_idx = min(max(review_count - 1, 0), len(WINDOW_REVIEW_INTERVALS) - 1)
    interval = WINDOW_REVIEW_INTERVALS[win_idx]
    return interval if interval <= days_to_deadline else normal  # graduate, don't clamp
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/domain/test_review_scheduling.py -v`
Expected: PASS (7 passed)

- [ ] **Step 5: Commit** (only if user has asked for commits)

```bash
git add dsa_coach/domain/review_scheduling.py tests/domain/test_review_scheduling.py
git commit -m "feat: pure interview run-up review scheduling functions"
```

---

## Task 3: Wire `record_review` to the interview-aware cadence

**Files:**
- Modify: `dsa_coach/tools/progress_review.py:1-17` (imports), `:106-160` (record_review body)
- Test: `tests/tools/test_record_review_cadence.py`

- [ ] **Step 1: Write the failing tests**

```python
"""record_review should use the interview-aware cadence when an interview date is set."""

from datetime import datetime
from pathlib import Path

import pytest
import pytest_asyncio

from dsa_coach.storage.db import Database
from dsa_coach.storage.models import QuestCompletion
from dsa_coach.tools.consolidated import record_review


@pytest_asyncio.fixture
async def test_db(tmp_path: Path):
    db = Database(tmp_path / "test.db")
    await db.connect()
    yield db
    await db.close()


async def _seed(db: Database, user_id: str = "default") -> None:
    await db.upsert_quest_completion(
        QuestCompletion(
            id=f"{user_id}_arrays_hashing_two_sum",
            user_id=user_id,
            quest_id="arrays_hashing_two_sum",
            pattern_id="arrays_hashing",
            completed_at=datetime.now(),
            review_count=0,
        )
    )


@pytest.mark.asyncio
async def test_record_review_uses_window_cadence_with_interview_date(test_db: Database):
    await _seed(test_db)
    # Interview far enough out that the run-up window is active today.
    future = (datetime.now().date().replace(day=1)).isoformat()  # placeholder, override below
    interview = (datetime.now()).date()
    # Set interview ~20 days out so deadline (interview-9) is ~11 days out -> in run-up.
    from datetime import timedelta

    interview = (datetime.now().date() + timedelta(days=20)).isoformat()
    await test_db.set_interview_date("default", interview)

    result = await record_review(db=test_db, quest_id="arrays_hashing_two_sum")
    assert result.success
    # First review in run-up -> window interval 2 (not normal 3).
    assert result.data["next_review_in_days"] == 2


@pytest.mark.asyncio
async def test_record_review_falls_back_to_normal_without_interview_date(test_db: Database):
    await _seed(test_db)
    result = await record_review(db=test_db, quest_id="arrays_hashing_two_sum")
    assert result.success
    # No interview date -> normal cadence: first review -> REVIEW_INTERVALS[1] = 3.
    assert result.data["next_review_in_days"] == 3
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/tools/test_record_review_cadence.py -v`
Expected: FAIL — first test asserts `2` but current code returns `3` (normal cadence
regardless of interview date).

- [ ] **Step 3: Update imports** in `dsa_coach/tools/progress_review.py`

Replace the top imports block:

```python
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Literal

from ..constants import REVIEW_INTERVALS
from ..curriculum import get_pattern_name, get_problem_name
from ..storage.db import Database
from .quest_helpers import (
    _find_quest,
    _get_solutions_dir,
    _normalize_quest_id,
    _resolve_canonical_quest_id,
)
from .registry import ToolResult, tool
```

with:

```python
from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Literal

from ..constants import INTERVIEW_REVIEW_BUFFER_DAYS
from ..curriculum import get_pattern_name, get_problem_name
from ..domain.review_scheduling import next_review_interval
from ..storage.db import Database
from .quest_helpers import (
    _find_quest,
    _get_solutions_dir,
    _normalize_quest_id,
    _resolve_canonical_quest_id,
)
from .registry import ToolResult, tool
```

- [ ] **Step 4: Add the deadline helper** just above the `record_review` definition
(after `get_progress_summary`):

```python
async def _resolve_review_deadline(db: Database, user_id: str) -> date | None:
    """Review deadline = interview_date - buffer; None when no interview date set."""
    iso = await db.get_interview_date(user_id)
    if not iso:
        return None
    return date.fromisoformat(iso) - timedelta(days=INTERVIEW_REVIEW_BUFFER_DAYS)
```

- [ ] **Step 5: Replace the interval calculation** in `record_review`.

Replace:

```python
    completion.review_count += 1
    completion.last_reviewed = datetime.now()

    # Calculate next review interval (spaced repetition)
    if success:
        idx = min(completion.review_count, len(REVIEW_INTERVALS) - 1)
        completion.next_review_in = REVIEW_INTERVALS[idx]
    else:
        completion.next_review_in = 1
```

with:

```python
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
```

- [ ] **Step 6: Run tests to verify they pass**

Run: `pytest tests/tools/test_record_review_cadence.py -v`
Expected: PASS (2 passed)

- [ ] **Step 7: Run the existing canonicalization test (regression)**

Run: `pytest tests/tools/test_quest_id_canonicalization.py -v`
Expected: PASS (the existing `test_record_review_resolves_alias_to_existing_completion`
still passes — it sets no interview date, so falls back to normal; it only asserts
`review_count == 1`).

- [ ] **Step 8: Commit** (only if user has asked for commits)

```bash
git add dsa_coach/tools/progress_review.py tests/tools/test_record_review_cadence.py
git commit -m "feat: interview-aware cadence in record_review"
```

---

## Task 4: One-time reschedule script

**Files:**
- Create: `scripts/reschedule_reviews.py`
- Test: `tests/scripts/test_reschedule_reviews.py`

- [ ] **Step 1: Write the failing test**

```python
"""The reschedule script should pull completions into the run-up, curriculum order."""

from datetime import date, datetime, timedelta
from pathlib import Path

import pytest

from dsa_coach.storage.models import QuestCompletion
from dsa_coach.storage.sync import SyncDatabase
from scripts.reschedule_reviews import apply_plan, build_plan, order_completions


@pytest.fixture
def seeded_db(tmp_path: Path):
    with SyncDatabase(tmp_path / "coach.db") as db:
        for pid, qid, far in [
            ("graphs", "graphs_course_schedule", 30),
            ("arrays_hashing", "arrays_hashing_two_sum", 14),
            ("two_pointers", "two_pointers_3sum", 30),
        ]:
            db.upsert_quest_completion(
                QuestCompletion(
                    id=f"default_{qid}",
                    user_id="default",
                    quest_id=qid,
                    pattern_id=pid,
                    completed_at=datetime.now() - timedelta(days=5),
                    review_count=4,
                    last_reviewed=datetime.now(),
                    next_review_in=far,
                )
            )
        yield db


def test_order_completions_follows_curriculum(seeded_db: SyncDatabase):
    ordered = order_completions(seeded_db.get_completed_quests())
    patterns = [c.pattern_id for c in ordered]
    # arrays_hashing precedes two_pointers precedes graphs in the curriculum
    assert patterns.index("arrays_hashing") < patterns.index("two_pointers")
    assert patterns.index("two_pointers") < patterns.index("graphs")


def test_apply_plan_sets_first_pass_dates_and_resets_count(seeded_db: SyncDatabase):
    today = date(2026, 6, 7)
    plan, comp_by_id = build_plan(seeded_db, today, n_days=6)
    apply_plan(seeded_db, plan, comp_by_id, today)

    for c in seeded_db.get_completed_quests():
        assert c.review_count == 0
        due = c.last_reviewed.date() + timedelta(days=c.next_review_in)
        assert today < due <= date(2026, 6, 20)
        # next_review_in matches the planned first-pass day
        assert c.next_review_in == (plan[c.quest_id] - today).days
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/scripts/test_reschedule_reviews.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'scripts.reschedule_reviews'`
(create `tests/scripts/__init__.py` if needed for import; the repo has no `scripts`
package — import works because tests run from repo root, but add an empty
`tests/scripts/__init__.py` only if collection fails).

- [ ] **Step 3: Write the script**

```python
"""One-time: pull spaced-repetition reviews into the interview run-up (Phase 1).

Usage:
    python scripts/reschedule_reviews.py                 # dry run (default)
    python scripts/reschedule_reviews.py --apply
    python scripts/reschedule_reviews.py --apply --interview-date 2026-06-29

Run with the coaching app / dashboard closed (SQLite write lock). A timestamped backup
of coach.db is written before any change.
"""

from __future__ import annotations

import argparse
import shutil
from collections import Counter
from datetime import date, datetime, timedelta
from pathlib import Path

from dsa_coach.curriculum import get_curriculum
from dsa_coach.domain.review_scheduling import (
    distribute_first_pass,
    next_review_interval,
)
from dsa_coach.storage.db import DEFAULT_DB_PATH
from dsa_coach.storage.sync import SyncDatabase

DEFAULT_INTERVIEW_DATE = "2026-06-29"
FIRST_PASS_DAYS = 6
BUFFER_DAYS = 9  # keep in sync with constants.INTERVIEW_REVIEW_BUFFER_DAYS


def _pattern_order(mode: str = "fast_track") -> dict[str, int]:
    return {p.get("pattern_id"): i for i, p in enumerate(get_curriculum(mode))}


def order_completions(completions, mode: str = "fast_track"):
    """Sort completions into curriculum pattern order, stable within a pattern."""
    order = _pattern_order(mode)
    fallback = len(order)
    return sorted(
        completions,
        key=lambda c: (order.get(c.pattern_id, fallback), c.completed_at, c.quest_id),
    )


def build_plan(db: SyncDatabase, today: date, n_days: int = FIRST_PASS_DAYS):
    """Return (quest_id -> first_review_date, quest_id -> completion)."""
    ordered = order_completions(db.get_completed_quests())
    quest_ids = [c.quest_id for c in ordered]
    plan = distribute_first_pass(quest_ids, today + timedelta(days=1), n_days)
    return plan, {c.quest_id: c for c in ordered}


def apply_plan(db: SyncDatabase, plan, comp_by_id, today: date) -> None:
    """Set each completion's first-pass due date and reset its review cycle."""
    midnight = datetime.combine(today, datetime.min.time())
    for quest_id, day in plan.items():
        comp = comp_by_id[quest_id]
        comp.last_reviewed = midnight
        comp.next_review_in = (day - today).days
        comp.review_count = 0
        db.upsert_quest_completion(comp)


def _simulate_load(plan, today: date, deadline: date) -> Counter:
    """Projected total daily reviews (first pass + on-time reappearances)."""
    load: Counter = Counter()
    for first_day in plan.values():
        cur, rc = first_day, 0
        load[cur] += 1
        while True:
            rc += 1
            interval = next_review_interval(rc, True, cur, deadline)
            nxt = cur + timedelta(days=interval)
            if nxt > deadline:
                break
            load[nxt] += 1
            cur = nxt
    return load


def _print_plan(plan, comp_by_id, today: date, deadline: date) -> None:
    by_day: dict[date, list[str]] = {}
    for qid, day in plan.items():
        by_day.setdefault(day, []).append(comp_by_id[qid].pattern_id)
    print(f"\nFirst-pass schedule (deadline {deadline}):")
    for day in sorted(by_day):
        cnt = Counter(by_day[day])
        desc = ", ".join(f"{k}x{v}" for k, v in cnt.items())
        print(f"  {day} {day.strftime('%a')}: {len(by_day[day]):2d}  [{desc}]")
    load = _simulate_load(plan, today, deadline)
    print("\nProjected total daily load (first pass + on-time reappearances):")
    d = today + timedelta(days=1)
    while d <= deadline:
        print(f"  {d} {d.strftime('%a')}: {load.get(d, 0)}")
        d += timedelta(days=1)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--apply", action="store_true", help="write changes (default: dry run)")
    ap.add_argument("--interview-date", default=DEFAULT_INTERVIEW_DATE)
    ap.add_argument("--db", default=str(DEFAULT_DB_PATH))
    args = ap.parse_args()

    today = date.today()
    deadline = date.fromisoformat(args.interview_date) - timedelta(days=BUFFER_DAYS)

    with SyncDatabase(args.db) as db:
        plan, comp_by_id = build_plan(db, today)
        _print_plan(plan, comp_by_id, today, deadline)

        if not args.apply:
            print("\n[dry run] no changes written. Re-run with --apply to commit.")
            return

        backup = Path(args.db).with_suffix(
            f".bak-{datetime.now():%Y%m%d-%H%M%S}.db"
        )
        shutil.cop2 = shutil.copy2  # noqa: E305  (clarity)
        shutil.copy2(args.db, backup)
        print(f"\nBackup written: {backup}")

        db.set_interview_date("default", args.interview_date)
        apply_plan(db, plan, comp_by_id, today)
        print(f"Applied. Interview date set to {args.interview_date}. "
              f"{len(plan)} reviews rescheduled.")


if __name__ == "__main__":
    main()
```

> Note: remove the stray `shutil.cop2 = shutil.copy2` line — it was an editing artifact;
> the real call is `shutil.copy2(args.db, backup)`. (Listed here so the engineer deletes
> it rather than copying it.)

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/scripts/test_reschedule_reviews.py -v`
Expected: PASS (2 passed)

- [ ] **Step 5: Commit** (only if user has asked for commits)

```bash
git add scripts/reschedule_reviews.py tests/scripts/test_reschedule_reviews.py
git commit -m "feat: one-time interview review reschedule script"
```

---

## Task 5: Full suite + real dry-run verification

- [ ] **Step 1: Run the whole test suite**

Run: `pytest`
Expected: all pass (no regressions).

- [ ] **Step 2: Lint/format/type the changed files**

Run: `ruff check dsa_coach/ scripts/ tests/ --fix && ruff format dsa_coach/ scripts/ tests/`
Expected: clean.

- [ ] **Step 3: Real dry-run against coach.db (no writes)**

Run: `python scripts/reschedule_reviews.py`
Expected: prints the first-pass schedule and the projected daily load (≈ 6,6,11,11,10,10,
11,11,5,5,5,5,6) and `[dry run] no changes written.`

- [ ] **Step 4: STOP — show the dry-run output to the user and get explicit approval
  before `--apply`** (this writes user data in `coach.db`).

---

## Self-Review Notes

- **Spec coverage:** constants (T1), pure fns incl. graduate + failure=1 (T2),
  interview-aware record_review + no-date fallback (T3), reschedule script w/ backup +
  dry-run + curriculum order + review_count reset (T4), full-suite + real dry-run (T5).
  `complete_quest` intentionally unchanged (spec §4).
- **Type consistency:** `distribute_first_pass(quest_ids, start_day, n_days)` and
  `next_review_interval(review_count, success, today, deadline)` signatures are identical
  across module, tests, record_review, and script.
- **Data safety:** apply path is gated behind `--apply` + backup + a manual approval stop
  (T5 Step 4). Per repo rule, no commits unless the user asks.
