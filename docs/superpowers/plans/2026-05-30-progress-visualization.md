# Progress Visualization Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a Sprint Command Center and a Practice Matrix to the Streamlit dashboard so the user can see readiness, what's due for review, and a per-day problem×day history before their interview.

**Architecture:** Two increments. Increment 1 (Command Center) needs only a new nullable `user_profiles.interview_date` column plus a pure `domain/readiness.py` and new read aggregators — it ships independently. Increment 2 (Practice Matrix) adds an append-only `practice_events` table written by `complete_quest`/`record_review`, backfilled once from `quest_completions`. All changes are additive; `quest_completions` and the spaced-repetition logic are untouched.

**Tech Stack:** Python 3.11+, aiosqlite (async `Database`) + sync wrapper, Pydantic models, Streamlit + Plotly dashboard, pytest (`asyncio_mode="auto"`).

**Spec:** `docs/superpowers/specs/2026-05-30-progress-visualization-design.md`

---

## File Structure

**Increment 1 — Command Center**
- Create: `dsa_coach/domain/__init__.py` — package marker.
- Create: `dsa_coach/domain/readiness.py` — pure helpers (urgency, due date, pace, readiness).
- Modify: `dsa_coach/storage/models.py` — add `interview_date` to `UserProfile`.
- Modify: `dsa_coach/storage/db.py` — add `_migrate_add_interview_date` to the `_ensure_schema` chain.
- Modify: `dsa_coach/storage/db_profiles.py` — map the new column; add `get_interview_date`/`set_interview_date`.
- Modify: `dsa_coach/storage/sync.py` — sync wrappers for the two new profile methods.
- Modify: `dsa_coach/web/data.py` — add `get_countdown`, `get_review_queue`; extend `get_dashboard_data`.
- Modify: `dsa_coach/web/dashboard.py` — split into tabs; add `render_command_center`.
- Tests: `tests/domain/test_readiness.py`, `tests/storage/test_interview_date.py`, additions to `tests/storage/test_sync.py`, `tests/web/test_command_center_data.py`, additions to `tests/web/test_dashboard.py`.

**Increment 2 — Practice Matrix**
- Modify: `dsa_coach/storage/schema.py` — add `practice_events` table to `SCHEMA_SQL`.
- Modify: `dsa_coach/storage/models.py` — add `PracticeEvent`.
- Modify: `dsa_coach/storage/db_quests.py` — `add_practice_event`, `get_practice_events`.
- Modify: `dsa_coach/storage/db.py` — add `_migrate_seed_practice_events` to the chain.
- Modify: `dsa_coach/storage/sync.py` — sync wrappers for events.
- Modify: `dsa_coach/tools/session_quest.py` — log a `solve` event in `complete_quest`.
- Modify: `dsa_coach/tools/progress_review.py` — log a `review` event in `record_review`.
- Modify: `dsa_coach/web/data.py` — add `get_practice_matrix`; extend `get_dashboard_data`.
- Modify: `dsa_coach/web/dashboard.py` — add `render_practice_matrix` in the Matrix tab.
- Tests: `tests/storage/test_practice_events.py`, additions to `tests/storage/test_sync.py`, `tests/tools/test_event_logging.py`, `tests/web/test_practice_matrix.py`.

**Migration mechanism note:** This repo has NO version-gated runner. Schema is `SCHEMA_SQL` (`CREATE TABLE IF NOT EXISTS`) re-run on every `connect()`, followed by idempotent `_migrate_*` methods in `Database._ensure_schema` that `PRAGMA table_info` then `ALTER` (see `_migrate_add_thinking_column`). The `interview_date` column is added by migration (NOT in `SCHEMA_SQL`), so it is exercised on every fresh connect. The `practice_events` table goes in `SCHEMA_SQL`. `migrations.py` is the legacy JSON importer and is not touched.

---

## Pre-flight

- [ ] **Step 0: Confirm green baseline**

Run: `pytest -q`
Expected: all tests pass (integration + harness skipped). Record the count.

---

# Increment 1 — Sprint Command Center

## Task 1: Pure readiness/scheduling domain module

**Files:**
- Create: `dsa_coach/domain/__init__.py`
- Create: `dsa_coach/domain/readiness.py`
- Test: `tests/domain/test_readiness.py`

- [ ] **Step 1: Write the failing test**

Create `tests/domain/test_readiness.py`:

```python
"""Tests for pure readiness/scheduling helpers."""

from datetime import date, datetime

from dsa_coach.domain.readiness import (
    classify_review_urgency,
    compute_readiness,
    pace_needed,
    review_due_date,
)


def test_review_due_date_uses_completion_when_never_reviewed():
    due = review_due_date(datetime(2026, 5, 1, 10, 0), None, 3)
    assert due == date(2026, 5, 4)


def test_review_due_date_uses_last_reviewed_when_present():
    due = review_due_date(datetime(2026, 5, 1, 10, 0), datetime(2026, 5, 10, 9, 0), 7)
    assert due == date(2026, 5, 17)


def test_classify_review_urgency_buckets():
    today = date(2026, 5, 30)
    assert classify_review_urgency(date(2026, 5, 29), today) == "overdue"
    assert classify_review_urgency(date(2026, 5, 30), today) == "due_today"
    assert classify_review_urgency(date(2026, 5, 31), today) == "upcoming"


def test_pace_needed():
    assert pace_needed(20, 10) == 2.0
    assert pace_needed(15, 7) == 2.1
    assert pace_needed(5, 0) is None


def test_compute_readiness_full_coverage_is_100():
    assert compute_readiness([1.0, 1.0, 1.0], 1.0, 0) == 100


def test_compute_readiness_partial_coverage():
    # coverage = 0.5*1 = 0.5; base = 0.7*0.5 = 0.35 -> 35
    assert compute_readiness([1.0, 0.0, 0.0], 0.0, 0) == 35


def test_compute_readiness_overdue_penalty_applies():
    # base = 1.0; penalty = min(10,10)*0.015 = 0.15 -> 0.85 -> 85
    assert compute_readiness([1.0, 1.0, 1.0], 1.0, 10) == 85
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/domain/test_readiness.py -q`
Expected: FAIL — `ModuleNotFoundError: No module named 'dsa_coach.domain.readiness'`.

- [ ] **Step 3: Write minimal implementation**

Create `dsa_coach/domain/__init__.py`:

```python
"""Pure business logic (no I/O, no DB, no env, no printing)."""
```

Create `dsa_coach/domain/readiness.py`:

```python
"""Pure helpers for interview readiness and spaced-repetition scheduling.

No I/O, no DB, no env reads, no printing — safe to unit test in isolation.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta

# Weights for the three Google-L6 slices in the readiness estimate.
SLICE_WEIGHTS: tuple[float, float, float] = (0.5, 0.3, 0.2)


def review_due_date(
    completed_at: datetime,
    last_reviewed: datetime | None,
    next_review_in: int,
) -> date:
    """Date the next spaced-repetition review is due.

    Mirrors ``QuestMixin.get_due_reviews``: count ``next_review_in`` days from
    the most recent touch (last review if present, else first completion).
    """
    base = (last_reviewed or completed_at).date()
    return base + timedelta(days=next_review_in)


def classify_review_urgency(due: date, today: date) -> str:
    """Bucket a due date into ``'overdue' | 'due_today' | 'upcoming'``."""
    if due < today:
        return "overdue"
    if due == today:
        return "due_today"
    return "upcoming"


def pace_needed(remaining: int, days_left: int) -> float | None:
    """Problems/day needed to finish ``remaining`` in ``days_left`` (None if no time)."""
    if days_left <= 0:
        return None
    return round(remaining / days_left, 1)


def compute_readiness(
    slice_fractions: list[float],
    mastered_fraction: float,
    overdue_count: int,
) -> int:
    """Transparent readiness estimate (0-100). Always surfaced as an estimate.

    base = 0.7 * weighted slice coverage + 0.3 * fraction of patterns mastered,
    minus a small capped penalty for overdue reviews.
    """
    coverage = sum(
        w * f for w, f in zip(SLICE_WEIGHTS, slice_fractions, strict=False)
    )
    base = 0.7 * coverage + 0.3 * mastered_fraction
    penalty = min(overdue_count, 10) * 0.015
    score = max(0.0, min(1.0, base - penalty))
    return round(score * 100)
```

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/domain/test_readiness.py -q`
Expected: PASS (7 tests).

- [ ] **Step 5: Commit**

```bash
git add dsa_coach/domain/__init__.py dsa_coach/domain/readiness.py tests/domain/test_readiness.py
git commit -m "feat: add pure readiness/scheduling domain helpers"
```

---

## Task 2: Persist `interview_date` (model + column migration + profile CRUD)

**Files:**
- Modify: `dsa_coach/storage/models.py` (`UserProfile`, ~line 52)
- Modify: `dsa_coach/storage/db.py` (`_ensure_schema`, ~line 60)
- Modify: `dsa_coach/storage/db_profiles.py` (`get_or_create_profile`, +new methods)
- Test: `tests/storage/test_interview_date.py`

- [ ] **Step 1: Write the failing test**

Create `tests/storage/test_interview_date.py`:

```python
"""Tests for interview_date persistence on user_profiles."""

import tempfile
from pathlib import Path

import pytest
import pytest_asyncio

from dsa_coach.storage.db import Database


@pytest_asyncio.fixture
async def test_db():
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        db_path = Path(f.name)
    db = Database(db_path)
    await db.connect()
    yield db
    await db.close()
    db_path.unlink(missing_ok=True)


@pytest.mark.asyncio
async def test_interview_date_defaults_none(test_db):
    profile = await test_db.get_or_create_profile("u1")
    assert profile.interview_date is None
    assert await test_db.get_interview_date("u1") is None


@pytest.mark.asyncio
async def test_set_and_get_interview_date(test_db):
    await test_db.set_interview_date("u1", "2026-06-14")
    assert await test_db.get_interview_date("u1") == "2026-06-14"
    profile = await test_db.get_or_create_profile("u1")
    assert profile.interview_date == "2026-06-14"


@pytest.mark.asyncio
async def test_set_interview_date_preserves_other_fields(test_db):
    p = await test_db.get_or_create_profile("u1")
    p.name = "Sarang"
    p.quests_completed = 5
    await test_db.update_profile(p)

    await test_db.set_interview_date("u1", "2026-06-14")

    p2 = await test_db.get_or_create_profile("u1")
    assert p2.name == "Sarang"
    assert p2.quests_completed == 5
    assert p2.interview_date == "2026-06-14"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/storage/test_interview_date.py -q`
Expected: FAIL — `AttributeError: 'Database' object has no attribute 'get_interview_date'`.

- [ ] **Step 3: Write minimal implementation**

In `dsa_coach/storage/models.py`, add to `UserProfile` (after `last_active`):

```python
    interview_date: str | None = Field(
        default=None, description="Interview date (ISO 'YYYY-MM-DD') for countdown"
    )
```

In `dsa_coach/storage/db.py`, extend `_ensure_schema` (call the new migration after the thinking-column one):

```python
    async def _ensure_schema(self) -> None:
        """Create tables if they don't exist."""
        await self.conn.executescript(SCHEMA_SQL)
        await self.conn.commit()

        # Migration: Add thinking column if it doesn't exist (for existing DBs)
        await self._migrate_add_thinking_column()
        await self._migrate_add_interview_date()
```

And add the method (next to `_migrate_add_thinking_column`):

```python
    async def _migrate_add_interview_date(self) -> None:
        """Add nullable interview_date column to user_profiles if missing."""
        async with self.conn.execute("PRAGMA table_info(user_profiles)") as cursor:
            columns = [row["name"] async for row in cursor]
        if "interview_date" not in columns:
            await self.conn.execute(
                "ALTER TABLE user_profiles ADD COLUMN interview_date TEXT"
            )
            await self.conn.commit()
```

In `dsa_coach/storage/db_profiles.py`, map the column in the existing-row branch of `get_or_create_profile`:

```python
                return UserProfile(
                    id=row["id"],
                    name=row["name"],
                    quests_completed=row["quests_completed"],
                    created_at=datetime.fromisoformat(row["created_at"]),
                    last_active=datetime.fromisoformat(row["last_active"]),
                    interview_date=row["interview_date"],
                )
```

And add two methods to `ProfileMixin`:

```python
    async def get_interview_date(self, user_id: str = "default") -> str | None:
        """Return the stored interview date (ISO string) or None."""
        async with self.conn.execute(
            "SELECT interview_date FROM user_profiles WHERE id = ?", (user_id,)
        ) as cursor:
            row = await cursor.fetchone()
            return row["interview_date"] if row else None

    async def set_interview_date(
        self, user_id: str, interview_date: str | None
    ) -> None:
        """Set/clear the interview date without touching other profile fields."""
        await self.get_or_create_profile(user_id)
        await self.conn.execute(
            "UPDATE user_profiles SET interview_date = ? WHERE id = ?",
            (interview_date, user_id),
        )
        await self.conn.commit()
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/storage/test_interview_date.py tests/storage/test_db.py -q`
Expected: PASS (interview-date tests + existing db tests still green).

- [ ] **Step 5: Commit**

```bash
git add dsa_coach/storage/models.py dsa_coach/storage/db.py dsa_coach/storage/db_profiles.py tests/storage/test_interview_date.py
git commit -m "feat: persist interview_date on user_profiles (additive migration)"
```

---

## Task 3: Sync wrappers for interview date

**Files:**
- Modify: `dsa_coach/storage/sync.py` (Profile Operations section, ~line 52)
- Test: `tests/storage/test_sync.py` (append)

- [ ] **Step 1: Write the failing test**

Append to `tests/storage/test_sync.py`:

```python
def test_sync_database_interview_date_roundtrip(tmp_path):
    db_path = tmp_path / "sync_interview.db"

    with SyncDatabase(db_path) as db:
        assert db.get_interview_date("u1") is None
        db.set_interview_date("u1", "2026-06-14")
        assert db.get_interview_date("u1") == "2026-06-14"

        profile = db.get_or_create_profile("u1")
        assert profile.interview_date == "2026-06-14"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/storage/test_sync.py::test_sync_database_interview_date_roundtrip -q`
Expected: FAIL — `AttributeError: 'SyncDatabase' object has no attribute 'get_interview_date'`.

- [ ] **Step 3: Write minimal implementation**

In `dsa_coach/storage/sync.py`, add to the Profile Operations section (after `update_profile`):

```python
    def get_interview_date(self, user_id: str = "default") -> str | None:
        """Return the stored interview date (ISO string) or None."""
        return self._run(self._db.get_interview_date(user_id))

    def set_interview_date(self, user_id: str, interview_date: str | None) -> None:
        """Set/clear the interview date."""
        self._run(self._db.set_interview_date(user_id, interview_date))
```

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/storage/test_sync.py -q`
Expected: PASS (all sync tests).

- [ ] **Step 5: Commit**

```bash
git add dsa_coach/storage/sync.py tests/storage/test_sync.py
git commit -m "feat: expose interview_date via SyncDatabase"
```

---

## Task 4: Command Center data aggregators (`get_countdown`, `get_review_queue`)

**Files:**
- Modify: `dsa_coach/web/data.py` (imports at top; new functions; extend `get_dashboard_data`)
- Test: `tests/web/test_command_center_data.py`

- [ ] **Step 1: Write the failing test**

Create `tests/web/test_command_center_data.py`:

```python
"""Tests for Command Center data aggregators."""

from datetime import date, datetime, timedelta
from unittest.mock import MagicMock

from dsa_coach.storage.models import QuestCompletion


def test_get_countdown_none_when_no_interview_date():
    from dsa_coach.web.data import get_countdown

    mock_db = MagicMock()
    mock_db.get_interview_date.return_value = None
    assert get_countdown(mock_db) is None


def test_get_countdown_computes_days_left():
    from dsa_coach.web.data import get_countdown

    target = date.today() + timedelta(days=15)
    mock_db = MagicMock()
    mock_db.get_interview_date.return_value = target.isoformat()

    result = get_countdown(mock_db)
    assert result["days_left"] == 15
    assert result["interview_date"] == target.isoformat()


def test_get_review_queue_buckets_by_urgency():
    from dsa_coach.web.data import get_review_queue

    today = datetime.now()
    mock_db = MagicMock()
    mock_db.get_completed_quests.return_value = [
        # last reviewed 10 days ago, interval 3 -> overdue
        QuestCompletion(
            id="t1", quest_id="q_overdue", pattern_id="p1",
            completed_at=today - timedelta(days=20),
            last_reviewed=today - timedelta(days=10), next_review_in=3,
        ),
        # completed today, interval 1 -> upcoming (due tomorrow)
        QuestCompletion(
            id="t2", quest_id="q_upcoming", pattern_id="p2",
            completed_at=today, last_reviewed=today, next_review_in=1,
        ),
    ]

    queue = get_review_queue(mock_db)
    assert [r["quest_id"] for r in queue["overdue"]] == ["q_overdue"]
    assert [r["quest_id"] for r in queue["upcoming"]] == ["q_upcoming"]
    assert queue["due_today"] == []
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/web/test_command_center_data.py -q`
Expected: FAIL — `ImportError: cannot import name 'get_countdown'`.

- [ ] **Step 3: Write minimal implementation**

In `dsa_coach/web/data.py`, add the import near the top (after the existing `from dsa_coach.storage...` imports):

```python
from dsa_coach.domain.readiness import (
    classify_review_urgency,
    compute_readiness,
    review_due_date,
)
```

Add these functions (before `get_dashboard_data`):

```python
def get_countdown(db: SyncDatabase, user_id: str = "default") -> dict | None:
    """Days remaining until the interview, or None if no date is set."""
    iso = db.get_interview_date(user_id)
    if not iso:
        return None
    interview = date.fromisoformat(iso)
    days_left = (interview - date.today()).days
    return {"interview_date": iso, "days_left": days_left}


def get_review_queue(db: SyncDatabase, user_id: str = "default") -> dict[str, list[dict]]:
    """All completed problems bucketed by review urgency.

    Uses the same classifier as the matrix row dots, so the two never disagree.
    """
    today = date.today()
    buckets: dict[str, list[dict]] = {"overdue": [], "due_today": [], "upcoming": []}
    for c in db.get_completed_quests(user_id):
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
```

Extend `get_dashboard_data` — inside the `with SyncDatabase() as db:` block, after `streak = calculate_streak(db, user_id)`:

```python
        countdown = get_countdown(db, user_id)
        review_queue = get_review_queue(db, user_id)
        slice_fractions = [
            (s["completed"] / s["total"]) if s["total"] else 0.0 for s in slices
        ]
        mastered_fraction = (
            sum(1 for p in patterns if p["mastered"]) / len(patterns)
            if patterns
            else 0.0
        )
        readiness_estimate = compute_readiness(
            slice_fractions, mastered_fraction, len(review_queue["overdue"])
        )
```

And add these keys to the returned dict (keep all existing keys):

```python
            "countdown": countdown,
            "review_queue": review_queue,
            "readiness_estimate": readiness_estimate,
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/web/test_command_center_data.py tests/web/test_data.py -q`
Expected: PASS (new aggregators + existing data tests, including `test_returns_all_required_keys`, still green).

- [ ] **Step 5: Commit**

```bash
git add dsa_coach/web/data.py tests/web/test_command_center_data.py
git commit -m "feat: add countdown, review queue, and readiness estimate to dashboard data"
```

---

## Task 5: Command Center tab in the dashboard

**Files:**
- Modify: `dsa_coach/web/dashboard.py` (`main`, +`render_command_center`)
- Test: `tests/web/test_dashboard.py` (extend `FakeStreamlit`, update `main` test, add a Command Center test)

- [ ] **Step 1: Write the failing test**

In `tests/web/test_dashboard.py`, extend `FakeStreamlit` with `tabs` and `date_input` (add these methods to the class):

```python
    def tabs(self, labels):
        self.tab_labels = list(labels)
        return [DummyContext() for _ in labels]

    def date_input(self, *_args, **_kwargs):
        return self.date_value

    def warning(self, message: str):
        self.warning_messages.append(message)
```

Add to `FakeStreamlit.__init__`:

```python
        self.tab_labels: list[str] = []
        self.date_value = None
        self.warning_messages: list[str] = []
```

Add `_sample_dashboard_data()` keys (so the Command Center renderer has data):

```python
        "countdown": {"interview_date": "2026-06-14", "days_left": 15},
        "review_queue": {
            "overdue": [
                {"quest_id": "trapping_rain_water", "pattern_id": "two_pointers",
                 "due_date": "2026-05-27", "days_overdue": 3, "review_count": 1}
            ],
            "due_today": [],
            "upcoming": [],
        },
        "readiness_estimate": 72,
        "weak_patterns": [],
```

Add a new test and replace the old `test_dashboard_main_orchestrates_renderer_calls`:

```python
def test_render_command_center_shows_readiness_and_overdue(monkeypatch):
    fake_st = FakeStreamlit()
    monkeypatch.setattr(dashboard, "st", fake_st)

    dashboard.render_command_center(_sample_dashboard_data())

    readiness = [m for m in fake_st.metric_calls if m[0] == "Readiness (est.)"]
    assert readiness and readiness[0][1] == "72%"
    # the overdue problem name appears somewhere in the rendered captions/markdown
    blob = " ".join(fake_st.caption_messages + fake_st.markdown_calls)
    assert "trapping_rain_water" in blob or "Trapping Rain Water" in blob


def test_dashboard_main_renders_two_tabs(monkeypatch):
    fake_st = FakeStreamlit()
    data = _sample_dashboard_data()
    calls: dict[str, int] = {}

    monkeypatch.setattr(dashboard, "st", fake_st)
    monkeypatch.setattr(dashboard, "get_dashboard_data", lambda: data)
    monkeypatch.setattr(
        dashboard, "render_command_center", lambda _d: calls.__setitem__("cmd", 1)
    )
    monkeypatch.setattr(
        dashboard, "render_matrix_tab", lambda _d: calls.__setitem__("matrix_tab", 1)
    )

    dashboard.main()

    assert fake_st.tab_labels == ["Command Center", "Practice Matrix"]
    assert calls.get("cmd") == 1
    assert calls.get("matrix_tab") == 1
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/web/test_dashboard.py -q`
Expected: FAIL — `AttributeError: module 'dsa_coach.web.dashboard' has no attribute 'render_command_center'`.

- [ ] **Step 3: Write minimal implementation**

In `dsa_coach/web/dashboard.py`, replace the body of `main()` with a tabbed layout:

```python
def main():
    """Main dashboard entry point."""
    data = get_dashboard_data()
    st.title("Google L6 Interview Prep")

    tab_cmd, tab_matrix = st.tabs(["Command Center", "Practice Matrix"])
    with tab_cmd:
        render_command_center(data)
    with tab_matrix:
        render_matrix_tab(data)
```

Add a new renderer (above `main`):

```python
def render_command_center(data: dict):
    """Decision-first view: countdown, readiness, and the review queue."""
    cols = st.columns(3)
    countdown = data.get("countdown")
    with cols[0]:
        if countdown:
            st.metric("Interview in", f"{countdown['days_left']}d")
        else:
            st.metric("Interview in", "—")
    with cols[1]:
        st.metric("Readiness (est.)", f"{data.get('readiness_estimate', 0)}%")
    with cols[2]:
        st.metric("Streak", f"{data.get('streak', 0)}d")

    if not countdown:
        st.warning("Set your interview date in the Practice Matrix tab to see a countdown.")

    queue = data.get("review_queue", {"overdue": [], "due_today": [], "upcoming": []})
    st.markdown("**Today's review queue**")
    overdue, due_today = queue["overdue"], queue["due_today"]
    if not overdue and not due_today:
        st.success("Nothing overdue or due today.")
    for r in overdue:
        name = r["quest_id"].replace("_", " ").title()
        st.caption(f"🔴 {name} · {r['pattern_id']} — {r['days_overdue']}d overdue")
    for r in due_today:
        name = r["quest_id"].replace("_", " ").title()
        st.caption(f"🟠 {name} · {r['pattern_id']} — due today")

    render_slice_progress_compact(data)
    render_pattern_table_compact(data)
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/web/test_dashboard.py -q`
Expected: PASS (new Command Center test + two-tab main test + remaining render tests).

- [ ] **Step 5: Add the interview-date picker and the matrix-tab wrapper**

Add a date picker that persists the interview date, and a `render_matrix_tab` wrapper so `main`'s second tab is a single, stable, easily-mocked function across both increments. In Increment 1 it shows the picker + the existing problem table; Task 11 swaps the table for the matrix. `main` already calls `render_matrix_tab(data)` (Step 3), and the orchestration test patches `render_matrix_tab`, so it never opens the real DB.

```python
def render_interview_date_picker():
    """Date picker that persists the interview date via SyncDatabase."""
    from datetime import date

    from dsa_coach.storage.sync import SyncDatabase

    with SyncDatabase() as db:
        current = db.get_interview_date()
        default = date.fromisoformat(current) if current else None
        picked = st.date_input("Interview date", value=default)
        if picked and (current is None or picked.isoformat() != current):
            db.set_interview_date("default", picked.isoformat())


def render_matrix_tab(data: dict):
    """Second dashboard tab: interview-date picker + problem view."""
    render_interview_date_picker()
    render_problem_table(data)
```

Run: `pytest tests/web/test_dashboard.py -q`
Expected: PASS (the `date_input` stub returns `self.date_value=None`, so the picker no-ops in tests).

- [ ] **Step 6: Manual smoke check**

Run: `python coach.py dashboard`
Expected: dashboard opens with two tabs; Command Center shows readiness/countdown/queue; Practice Matrix tab shows the date picker + existing problem list. `python coach.py` still starts the agent.

- [ ] **Step 7: Commit**

```bash
git add dsa_coach/web/dashboard.py tests/web/test_dashboard.py
git commit -m "feat: add Command Center tab with countdown, readiness, and review queue"
```

---

# Increment 2 — Practice Matrix

## Task 6: `practice_events` table, model, and async CRUD

**Files:**
- Modify: `dsa_coach/storage/schema.py` (add table before the `schema_version` block)
- Modify: `dsa_coach/storage/models.py` (add `PracticeEvent`)
- Modify: `dsa_coach/storage/db_quests.py` (imports + two methods)
- Test: `tests/storage/test_practice_events.py`

- [ ] **Step 1: Write the failing test**

Create `tests/storage/test_practice_events.py`:

```python
"""Tests for practice_events CRUD and backfill."""

import tempfile
from datetime import datetime
from pathlib import Path

import pytest
import pytest_asyncio

from dsa_coach.storage.db import Database
from dsa_coach.storage.models import QuestCompletion


@pytest_asyncio.fixture
async def test_db():
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        db_path = Path(f.name)
    db = Database(db_path)
    await db.connect()
    yield db
    await db.close()
    db_path.unlink(missing_ok=True)


@pytest.mark.asyncio
async def test_add_and_get_practice_event(test_db):
    await test_db.add_practice_event(
        user_id="u", quest_id="q1", pattern_id="p1",
        event_type="solve", success=True, time_minutes=20, hints_used=1,
    )
    events = await test_db.get_practice_events("u")
    assert len(events) == 1
    assert events[0].event_type == "solve"
    assert events[0].quest_id == "q1"
    assert events[0].time_minutes == 20
    assert events[0].success is True


@pytest.mark.asyncio
async def test_get_practice_events_ordered_by_date(test_db):
    await test_db.add_practice_event(
        user_id="u", quest_id="q1", pattern_id="p1", event_type="review",
        success=False, event_date=datetime(2026, 5, 10, 9, 0),
    )
    await test_db.add_practice_event(
        user_id="u", quest_id="q1", pattern_id="p1", event_type="solve",
        success=True, event_date=datetime(2026, 5, 1, 9, 0),
    )
    events = await test_db.get_practice_events("u")
    assert [e.event_type for e in events] == ["solve", "review"]
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/storage/test_practice_events.py -q`
Expected: FAIL — `AttributeError: 'Database' object has no attribute 'add_practice_event'`.

- [ ] **Step 3: Write minimal implementation**

In `dsa_coach/storage/schema.py`, insert before the `-- Schema version table` block:

```sql
    -- Practice events (append-only log of every solve/review)
    CREATE TABLE IF NOT EXISTS practice_events (
        id TEXT PRIMARY KEY,
        user_id TEXT NOT NULL DEFAULT 'default',
        quest_id TEXT NOT NULL,
        pattern_id TEXT NOT NULL,
        event_type TEXT NOT NULL,
        event_date TEXT NOT NULL,
        success INTEGER NOT NULL DEFAULT 1,
        time_minutes INTEGER,
        hints_used INTEGER NOT NULL DEFAULT 0
    );
    CREATE INDEX IF NOT EXISTS idx_practice_events_user ON practice_events(user_id);
    CREATE INDEX IF NOT EXISTS idx_practice_events_quest ON practice_events(user_id, quest_id);
    CREATE INDEX IF NOT EXISTS idx_practice_events_date ON practice_events(user_id, event_date);
```

In `dsa_coach/storage/models.py`, add after `QuestCompletion`:

```python
class PracticeEvent(BaseModel):
    """An append-only record of a single solve or review event."""

    id: str = Field(description="Unique ID (UUID)")
    user_id: str = Field(default="default")
    quest_id: str = Field(description="Quest this event refers to")
    pattern_id: str = Field(description="Pattern this quest belongs to")
    event_type: str = Field(description="Type: 'solve' | 'review'")
    event_date: datetime = Field(default_factory=datetime.now)
    success: bool = Field(default=True, description="Whether the attempt succeeded")
    time_minutes: int | None = Field(default=None)
    hints_used: int = Field(default=0)
```

In `dsa_coach/storage/db_quests.py`, add `import uuid` at the top and `PracticeEvent` to the models import:

```python
import uuid
from datetime import datetime

import aiosqlite

from .models import PracticeEvent, QuestCompletion
```

Add two methods to `QuestMixin`:

```python
    async def add_practice_event(
        self,
        user_id: str,
        quest_id: str,
        pattern_id: str,
        event_type: str,
        success: bool = True,
        time_minutes: int | None = None,
        hints_used: int = 0,
        event_date: datetime | None = None,
    ) -> str:
        """Append a solve/review event. Returns the new event id."""
        event_id = str(uuid.uuid4())
        when = event_date or datetime.now()
        await self.conn.execute(
            """
            INSERT INTO practice_events
                (id, user_id, quest_id, pattern_id, event_type, event_date,
                 success, time_minutes, hints_used)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                event_id, user_id, quest_id, pattern_id, event_type,
                when.isoformat(), 1 if success else 0, time_minutes, hints_used,
            ),
        )
        await self.conn.commit()
        return event_id

    async def get_practice_events(
        self, user_id: str = "default", since: datetime | None = None
    ) -> list[PracticeEvent]:
        """Get practice events for a user, oldest first."""
        query = "SELECT * FROM practice_events WHERE user_id = ?"
        params: list = [user_id]
        if since is not None:
            query += " AND event_date >= ?"
            params.append(since.isoformat())
        query += " ORDER BY event_date"

        events: list[PracticeEvent] = []
        async with self.conn.execute(query, params) as cursor:
            async for row in cursor:
                events.append(
                    PracticeEvent(
                        id=row["id"],
                        user_id=row["user_id"],
                        quest_id=row["quest_id"],
                        pattern_id=row["pattern_id"],
                        event_type=row["event_type"],
                        event_date=datetime.fromisoformat(row["event_date"]),
                        success=bool(row["success"]),
                        time_minutes=row["time_minutes"],
                        hints_used=row["hints_used"],
                    )
                )
        return events
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/storage/test_practice_events.py -q`
Expected: PASS (2 tests).

- [ ] **Step 5: Commit**

```bash
git add dsa_coach/storage/schema.py dsa_coach/storage/models.py dsa_coach/storage/db_quests.py tests/storage/test_practice_events.py
git commit -m "feat: add append-only practice_events table and CRUD"
```

---

## Task 7: One-time backfill of `practice_events` from `quest_completions`

**Files:**
- Modify: `dsa_coach/storage/db.py` (`import uuid`; add `_migrate_seed_practice_events`; call it in `_ensure_schema`)
- Test: `tests/storage/test_practice_events.py` (append)

- [ ] **Step 1: Write the failing test**

Append to `tests/storage/test_practice_events.py`:

```python
@pytest.mark.asyncio
async def test_seed_backfills_solve_and_latest_review(test_db):
    # q1: solved, never reviewed -> one solve event
    await test_db.upsert_quest_completion(
        QuestCompletion(
            id="default_q1", user_id="default", quest_id="q1", pattern_id="p",
            completed_at=datetime(2026, 5, 1, 10, 0), success=True,
        )
    )
    # q2: solved + reviewed twice -> solve event + one review event
    await test_db.upsert_quest_completion(
        QuestCompletion(
            id="default_q2", user_id="default", quest_id="q2", pattern_id="p",
            completed_at=datetime(2026, 5, 1, 10, 0), review_count=2,
            last_reviewed=datetime(2026, 5, 8, 10, 0),
        )
    )

    await test_db._migrate_seed_practice_events()

    events = await test_db.get_practice_events("default")
    types = sorted(e.event_type for e in events)
    assert types == ["review", "solve", "solve"]


@pytest.mark.asyncio
async def test_seed_is_idempotent(test_db):
    await test_db.upsert_quest_completion(
        QuestCompletion(
            id="default_q1", user_id="default", quest_id="q1", pattern_id="p",
            completed_at=datetime(2026, 5, 1, 10, 0), success=True,
        )
    )
    await test_db._migrate_seed_practice_events()
    first = await test_db.get_practice_events("default")
    await test_db._migrate_seed_practice_events()
    second = await test_db.get_practice_events("default")
    assert len(first) == len(second) == 1
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/storage/test_practice_events.py -q`
Expected: FAIL — `AttributeError: 'Database' object has no attribute '_migrate_seed_practice_events'`.

- [ ] **Step 3: Write minimal implementation**

In `dsa_coach/storage/db.py`, add `import uuid` at the top. Call the seed at the end of `_ensure_schema`:

```python
        await self._migrate_add_thinking_column()
        await self._migrate_add_interview_date()
        await self._migrate_seed_practice_events()
```

Add the method:

```python
    async def _migrate_seed_practice_events(self) -> None:
        """One-time backfill of practice_events from quest_completions.

        Idempotent: only seeds when practice_events is empty. Seeds one 'solve'
        event per completion and one 'review' event for the most recent review
        (older reviews were never stored). Seeded reviews assume success=1.
        """
        async with self.conn.execute(
            "SELECT COUNT(*) AS n FROM practice_events"
        ) as cursor:
            row = await cursor.fetchone()
            if row["n"] > 0:
                return

        async with self.conn.execute(
            """
            SELECT user_id, quest_id, pattern_id, completed_at, time_minutes,
                   hints_used, success, review_count, last_reviewed
            FROM quest_completions
            """
        ) as cursor:
            rows = [dict(r) async for r in cursor]

        for r in rows:
            await self.conn.execute(
                """
                INSERT INTO practice_events
                    (id, user_id, quest_id, pattern_id, event_type, event_date,
                     success, time_minutes, hints_used)
                VALUES (?, ?, ?, ?, 'solve', ?, ?, ?, ?)
                """,
                (
                    str(uuid.uuid4()), r["user_id"], r["quest_id"], r["pattern_id"],
                    r["completed_at"], r["success"], r["time_minutes"], r["hints_used"],
                ),
            )
            if r["review_count"] and r["last_reviewed"]:
                await self.conn.execute(
                    """
                    INSERT INTO practice_events
                        (id, user_id, quest_id, pattern_id, event_type, event_date,
                         success, time_minutes, hints_used)
                    VALUES (?, ?, ?, ?, 'review', ?, 1, NULL, 0)
                    """,
                    (
                        str(uuid.uuid4()), r["user_id"], r["quest_id"],
                        r["pattern_id"], r["last_reviewed"],
                    ),
                )
        await self.conn.commit()
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/storage/test_practice_events.py -q`
Expected: PASS (4 tests). Also run `pytest tests/storage -q` — all green.

- [ ] **Step 5: Commit**

```bash
git add dsa_coach/storage/db.py tests/storage/test_practice_events.py
git commit -m "feat: backfill practice_events from existing completions (idempotent)"
```

---

## Task 8: Sync wrappers for practice events

**Files:**
- Modify: `dsa_coach/storage/sync.py` (Quest Completion section; import `PracticeEvent`)
- Test: `tests/storage/test_sync.py` (append)

- [ ] **Step 1: Write the failing test**

Append to `tests/storage/test_sync.py`:

```python
def test_sync_database_practice_events_roundtrip(tmp_path):
    db_path = tmp_path / "sync_events.db"

    with SyncDatabase(db_path) as db:
        db.add_practice_event(
            user_id="u", quest_id="q1", pattern_id="p1",
            event_type="solve", success=True, time_minutes=15,
        )
        events = db.get_practice_events("u")
        assert len(events) == 1
        assert events[0].event_type == "solve"
        assert events[0].time_minutes == 15
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/storage/test_sync.py::test_sync_database_practice_events_roundtrip -q`
Expected: FAIL — `AttributeError: 'SyncDatabase' object has no attribute 'add_practice_event'`.

- [ ] **Step 3: Write minimal implementation**

In `dsa_coach/storage/sync.py`, add `PracticeEvent` to the models import and these methods in the Quest Completion Operations section:

```python
    def add_practice_event(
        self,
        user_id: str,
        quest_id: str,
        pattern_id: str,
        event_type: str,
        success: bool = True,
        time_minutes: int | None = None,
        hints_used: int = 0,
        event_date=None,
    ) -> str:
        """Append a solve/review event."""
        return self._run(
            self._db.add_practice_event(
                user_id, quest_id, pattern_id, event_type,
                success, time_minutes, hints_used, event_date,
            )
        )

    def get_practice_events(self, user_id: str = "default", since=None) -> list[PracticeEvent]:
        """Get practice events for a user, oldest first."""
        return self._run(self._db.get_practice_events(user_id, since))
```

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/storage/test_sync.py -q`
Expected: PASS (all sync tests).

- [ ] **Step 5: Commit**

```bash
git add dsa_coach/storage/sync.py tests/storage/test_sync.py
git commit -m "feat: expose practice_events via SyncDatabase"
```

---

## Task 9: Log events from `complete_quest` and `record_review`

**Files:**
- Modify: `dsa_coach/tools/session_quest.py` (`complete_quest`, right after `upsert_quest_completion` ~line 362)
- Modify: `dsa_coach/tools/progress_review.py` (`record_review`, right after `upsert_quest_completion` ~line 137)
- Test: `tests/tools/test_event_logging.py`

- [ ] **Step 1: Write the failing test**

Create `tests/tools/test_event_logging.py`:

```python
"""Tests that solves and reviews append practice_events."""

from pathlib import Path

import pytest
import pytest_asyncio

from dsa_coach.storage.db import Database
from dsa_coach.tools.consolidated import complete_quest, record_review, start_quest


@pytest_asyncio.fixture
async def test_db(tmp_path: Path):
    db = Database(tmp_path / "test.db")
    await db.connect()
    yield db
    await db.close()


@pytest.mark.asyncio
async def test_complete_quest_logs_solve_event(test_db):
    await start_quest(
        db=test_db, quest_id="arrays_hashing_two_sum",
        open_browser=False, user_id="u",
    )
    await complete_quest(
        db=test_db, success=True, time_minutes=20, hints_used=1, user_id="u"
    )

    events = await test_db.get_practice_events("u")
    solves = [e for e in events if e.event_type == "solve"]
    assert len(solves) == 1
    assert solves[0].quest_id == "arrays_hashing_two_sum"
    assert solves[0].hints_used == 1


@pytest.mark.asyncio
async def test_record_review_logs_review_event_with_failure(test_db):
    await start_quest(
        db=test_db, quest_id="arrays_hashing_two_sum",
        open_browser=False, user_id="u",
    )
    await complete_quest(db=test_db, success=True, user_id="u")

    await record_review(
        db=test_db, quest_id="arrays_hashing_two_sum", success=False, user_id="u"
    )

    events = await test_db.get_practice_events("u")
    reviews = [e for e in events if e.event_type == "review"]
    assert len(reviews) == 1
    assert reviews[0].success is False
    assert reviews[0].quest_id == "arrays_hashing_two_sum"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/tools/test_event_logging.py -q`
Expected: FAIL — no `solve` events found (assertion on `len(solves) == 1`).

- [ ] **Step 3: Write minimal implementation**

In `dsa_coach/tools/session_quest.py`, in `complete_quest`, immediately after `await db.upsert_quest_completion(completion)`:

```python
    # Append-only practice event (matrix history). Snapshot logic above is untouched.
    await db.add_practice_event(
        user_id=user_id,
        quest_id=quest_id,
        pattern_id=pattern_id,
        event_type="solve",
        success=success,
        time_minutes=time_minutes,
        hints_used=hints_used,
    )
```

In `dsa_coach/tools/progress_review.py`, in `record_review`, immediately after `await db.upsert_quest_completion(completion)`:

```python
    # Append-only practice event (matrix history).
    await db.add_practice_event(
        user_id=user_id,
        quest_id=quest_id,
        pattern_id=completion.pattern_id,
        event_type="review",
        success=success,
    )
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/tools/test_event_logging.py tests/tools/test_complete_quest_idempotent.py -q`
Expected: PASS — new event tests green AND existing idempotency tests still green (snapshot behavior unchanged).

- [ ] **Step 5: Commit**

```bash
git add dsa_coach/tools/session_quest.py dsa_coach/tools/progress_review.py tests/tools/test_event_logging.py
git commit -m "feat: log solve/review events to practice_events from tools"
```

---

## Task 10: Practice Matrix data aggregator

**Files:**
- Modify: `dsa_coach/web/data.py` (`get_practice_matrix`; extend `get_dashboard_data`; ensure `timedelta`/`defaultdict` imported — both already are)
- Test: `tests/web/test_practice_matrix.py`

- [ ] **Step 1: Write the failing test**

Create `tests/web/test_practice_matrix.py`:

```python
"""Tests for the Practice Matrix aggregator."""

from datetime import datetime

from dsa_coach.storage.sync import SyncDatabase
from dsa_coach.web.data import get_practice_matrix


def test_matrix_includes_all_problems_and_marks_solve(tmp_path):
    db_path = tmp_path / "matrix.db"
    with SyncDatabase(db_path) as db:
        # Record a solve event for a real curriculum problem today.
        db.add_practice_event(
            user_id="default",
            quest_id="arrays_hashing_two_sum",
            pattern_id="arrays_hashing",
            event_type="solve",
            success=True,
            event_date=datetime.now(),
        )

        matrix = get_practice_matrix(db, window_days=7, user_id="default")

    # All curriculum problems appear as rows, grouped by pattern.
    all_rows = [p for pat in matrix["patterns"] for p in pat["problems"]]
    two_sum = next(r for r in all_rows if r["name"].lower().startswith("two sum"))
    today_key = matrix["days"][-1]
    assert two_sum["cells"].get(today_key) == "first"
    assert two_sum["status"] in {"overdue", "due_today", "ok"}


def test_matrix_marks_not_started_as_todo(tmp_path):
    db_path = tmp_path / "matrix2.db"
    with SyncDatabase(db_path) as db:
        matrix = get_practice_matrix(db, window_days=7, user_id="default")

    all_rows = [p for pat in matrix["patterns"] for p in pat["problems"]]
    # With no events at all, every row is 'todo' with empty cells.
    assert all_rows, "expected curriculum problems as rows"
    assert all(r["status"] == "todo" and r["cells"] == {} for r in all_rows)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/web/test_practice_matrix.py -q`
Expected: FAIL — `ImportError: cannot import name 'get_practice_matrix'`.

- [ ] **Step 3: Write minimal implementation**

In `dsa_coach/web/data.py` (`classify_review_urgency` and `review_due_date` were already imported in Task 4), add `get_practice_matrix`:

```python
def get_practice_matrix(
    db: SyncDatabase, window_days: int = 21, user_id: str = "default"
) -> dict:
    """Build a problem x day matrix from practice_events.

    Rows = every fast_track curriculum problem (done or not), grouped by pattern.
    Cells (only within the window) describe the day's event; the row status dot
    is the current review state, from the same classifier as the review queue.
    """
    problems = load_all_problems()
    events = db.get_practice_events(user_id)
    completions = {c.quest_id: c for c in db.get_completed_quests(user_id)}

    today = date.today()
    days = [today - timedelta(days=i) for i in range(window_days - 1, -1, -1)]
    day_keys = [d.isoformat() for d in days]
    day_key_set = set(day_keys)

    cells_by_quest: dict[str, dict[str, str]] = defaultdict(dict)
    for e in events:
        d = e.event_date.date().isoformat()
        if d not in day_key_set:
            continue
        if e.event_type == "solve":
            marker = "first"
        else:
            marker = "review_pass" if e.success else "review_fail"
        cells_by_quest[e.quest_id][d] = marker

    by_pattern: dict[str, list[dict]] = defaultdict(list)
    for p in problems:
        qid = p["problem_id"]
        comp = completions.get(qid)
        if comp:
            due = review_due_date(comp.completed_at, comp.last_reviewed, comp.next_review_in)
            urgency = classify_review_urgency(due, today)
            status = "ok" if urgency == "upcoming" else urgency
            first_solved = comp.completed_at.date().isoformat()
        else:
            status = "todo"
            first_solved = None
        by_pattern[p["pattern_id"]].append(
            {
                "name": p["problem_name"],
                "status": status,
                "first_solved": first_solved,
                "cells": cells_by_quest.get(qid, {}),
            }
        )

    patterns_out = [
        {
            "pattern": pid,
            "pattern_name": pid.replace("_", " ").title(),
            "problems": probs,
        }
        for pid, probs in by_pattern.items()
    ]
    return {"days": day_keys, "patterns": patterns_out}
```

Extend `get_dashboard_data` — inside the `with SyncDatabase() as db:` block:

```python
        matrix = get_practice_matrix(db, user_id=user_id)
```

And add to the returned dict:

```python
            "matrix": matrix,
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/web/test_practice_matrix.py tests/web/test_data.py -q`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add dsa_coach/web/data.py tests/web/test_practice_matrix.py
git commit -m "feat: add Practice Matrix aggregator (all problems x days)"
```

---

## Task 11: Render the Practice Matrix tab

**Files:**
- Modify: `dsa_coach/web/dashboard.py` (`render_practice_matrix`; wire into Matrix tab)
- Test: `tests/web/test_dashboard.py` (add matrix render test; extend sample data)

- [ ] **Step 1: Write the failing test**

In `tests/web/test_dashboard.py`, add `"matrix"` to `_sample_dashboard_data()`:

```python
        "matrix": {
            "days": ["2026-05-29", "2026-05-30"],
            "patterns": [
                {
                    "pattern": "two_pointers",
                    "pattern_name": "Two Pointers",
                    "problems": [
                        {
                            "name": "Two Sum II",
                            "status": "ok",
                            "first_solved": "2026-05-29",
                            "cells": {"2026-05-29": "first"},
                        }
                    ],
                }
            ],
        },
```

Add a test:

```python
def test_render_practice_matrix_emits_markdown(monkeypatch):
    fake_st = FakeStreamlit()
    monkeypatch.setattr(dashboard, "st", fake_st)

    dashboard.render_practice_matrix(_sample_dashboard_data())

    blob = " ".join(fake_st.markdown_calls)
    assert "Two Pointers" in blob
    assert "Two Sum II" in blob
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/web/test_dashboard.py::test_render_practice_matrix_emits_markdown -q`
Expected: FAIL — `AttributeError: module ... has no attribute 'render_practice_matrix'`.

- [ ] **Step 3: Write minimal implementation**

In `dsa_coach/web/dashboard.py`, add the renderer (cell glyphs are colored via inline HTML in a single markdown table):

```python
_CELL_GLYPH = {
    "first": "🟩",
    "review_pass": "🟦",
    "review_fail": "🟧",
}
_STATUS_DOT = {
    "overdue": "🔴",
    "due_today": "🟠",
    "ok": "🟢",
    "todo": "⬜",
}


def render_practice_matrix(data: dict):
    """Render the problem x day grid as a markdown table."""
    matrix = data.get("matrix", {"days": [], "patterns": []})
    days = matrix["days"]
    if not days:
        st.info("No data yet — solve a problem to start the matrix.")
        return

    day_labels = [d[8:10] for d in days]  # day-of-month
    header = "| | Problem | " + " | ".join(day_labels) + " |"
    sep = "|---|---|" + "|".join(["---"] * len(days)) + "|"
    lines = [header, sep]

    for pat in matrix["patterns"]:
        lines.append(f"| | **{pat['pattern_name']}** | " + " | ".join([""] * len(days)) + " |")
        for prob in pat["problems"]:
            dot = _STATUS_DOT.get(prob["status"], "⬜")
            cells = [_CELL_GLYPH.get(prob["cells"].get(d, ""), "") for d in days]
            lines.append(f"| {dot} | {prob['name']} | " + " | ".join(cells) + " |")

    st.markdown("\n".join(lines))
    st.caption("🟩 first solve · 🟦 review pass · 🟧 review fail · "
               "🔴 overdue · 🟠 due today · 🟢 ok · ⬜ not started")
```

Update `render_matrix_tab` to show the matrix instead of the plain table (the orchestration test in Task 5 patches `render_matrix_tab`, so it stays green unchanged):

```python
def render_matrix_tab(data: dict):
    """Second dashboard tab: interview-date picker + Practice Matrix."""
    render_interview_date_picker()
    render_practice_matrix(data)
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/web/test_dashboard.py -q`
Expected: PASS.

- [ ] **Step 5: Manual smoke check**

Run: `python coach.py dashboard`
Expected: Practice Matrix tab shows the grid (all problems grouped by pattern, day columns, colored cells, status dots) + the date picker. Command Center unchanged.

- [ ] **Step 6: Commit**

```bash
git add dsa_coach/web/dashboard.py tests/web/test_dashboard.py
git commit -m "feat: render Practice Matrix tab (problem x day grid)"
```

---

## Final Verification (regression gate, per spec §2/§8)

- [ ] **Step 1: Full suite**

Run: `pytest -q`
Expected: all green (same baseline count from Step 0, plus the new tests).

- [ ] **Step 2: Lint/format/types**

Run: `ruff check . --fix && ruff format . && mypy dsa_coach/`
Expected: clean.

- [ ] **Step 3: Entry points**

Run: `python coach.py dashboard` (open both tabs), then `python coach.py` (agent starts).
Expected: existing metrics, pattern table, due reviews, activity heatmap still render; every problem listed in the matrix; agent runs.

- [ ] **Step 4: No-regression confirmation**

Confirm a solve and a review through the agent still update `quest_completions`/progress as before (now also writing an event): inspect with a throwaway script or the dashboard. No schema reset required for existing `coach.db`.
