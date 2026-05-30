# Progress Visualization: Sprint Command Center + Practice Matrix

**Date:** 2026-05-30
**Status:** Approved design (pre-implementation)
**Context:** User has a Google L6 interview in ~15 days and needs to see where they are
in the curriculum, what is pending, and what is due for review — replacing a manual
Excel sheet (problems × days grid with green/orange/red status per cell).

---

## 1. Goal

Add two complementary, read-only views to the existing Streamlit dashboard:

1. **Sprint Command Center** — a decision-first "what do I do today?" view: interview
   countdown, readiness %, a traffic-light review queue (overdue / due today /
   upcoming), weakest patterns, and slice coverage.
2. **Practice Matrix** — the user's Excel sheet, made live: rows = **every curriculum
   problem** (done or not) grouped by pattern, columns = days, each cell shows what
   happened that day (first solve, review pass, review fail), with a per-row status dot
   (green / orange / red). Not-started problems appear as empty rows, exactly like the
   unchecked rows in the Excel sheet.

Both are **read** views. Data continues to be written by the coaching agent exactly as
today; these views only visualize it.

## 2. Hard Constraint: No Regression

This is the controlling constraint. Every change below is **additive**:

- `quest_completions` (the source of truth for "is a problem due") is **not modified**.
  Its schema, its read paths (`get_due_reviews`, `get_completed_quests`), and the
  spaced-repetition logic stay byte-for-byte the same.
- New persistence is in a **new table** (`practice_events`) and **one new nullable
  column** (`user_profiles.interview_date`). Both via additive migrations with
  defaults; no table drops, no row deletes, no DB reset.
- Existing dashboard **data functions** in `dsa_coach/web/data.py` are **kept** and
  reused (e.g. `load_all_problems`, `get_all_problems_with_status` feed the matrix); we
  only **add** new aggregators. The standalone problem-list *view* is folded into the
  matrix (same data, richer view), not removed — no problem disappears.
- The agent / LLM flow, agent tools' external behavior, and `quests.json` are
  unchanged. Tool changes are limited to *appending* an event row (existing return
  values and snapshot updates are untouched).
- Verified by: full `pytest` green before and after, plus the regression checklist in
  §8.

## 3. Where It Lives

Extend the existing dashboard (`python coach.py dashboard`). No new entrypoint, no new
CLI command. `dashboard.py` is reorganized into two Streamlit tabs:

- **Tab 1 — Command Center** (default): countdown, readiness, review queue, weakest
  patterns, slice coverage. Reuses most of the current `data.py` functions.
- **Tab 2 — Practice Matrix**: the problem × day grid (new). Because every problem is a
  row, this **subsumes** the existing filterable problem list; the slice/pattern/status
  filters move onto the matrix. (Keeping a plain list as a fallback toggle is optional.)

Reorganizing into tabs is a low-risk, reversible change; all current rendering helpers
are preserved and simply called from within a tab.

## 4. Data Model Changes

### 4.1 New table: `practice_events` (append-only)

```sql
CREATE TABLE IF NOT EXISTS practice_events (
    id TEXT PRIMARY KEY,                       -- UUID
    user_id TEXT NOT NULL DEFAULT 'default',
    quest_id TEXT NOT NULL,
    pattern_id TEXT NOT NULL,
    event_type TEXT NOT NULL,                  -- 'solve' | 'review'
    event_date TEXT NOT NULL,                  -- ISO datetime
    success INTEGER NOT NULL DEFAULT 1,        -- 1/0
    time_minutes INTEGER,                      -- nullable
    hints_used INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_practice_events_user ON practice_events(user_id);
CREATE INDEX IF NOT EXISTS idx_practice_events_quest ON practice_events(user_id, quest_id);
CREATE INDEX IF NOT EXISTS idx_practice_events_date ON practice_events(user_id, event_date);
```

This is the missing piece. Today the system keeps only the *latest* review snapshot per
problem (`last_reviewed` + `review_count`); it cannot reconstruct each individual
review. `practice_events` is the timestamped log that makes the per-day matrix accurate
going forward and supplies "first time vs. review vs. went-wrong" metadata per cell.

### 4.2 New column: `user_profiles.interview_date`

```sql
ALTER TABLE user_profiles ADD COLUMN interview_date TEXT;  -- nullable, ISO date
```

Drives the countdown and "problems/day needed" math. Set via a date picker in the
dashboard, persisted through `SyncDatabase`. Nullable: when unset, the countdown is
hidden and the rest of the dashboard works normally.

### 4.3 Migration (additive, idempotent, seeds history)

**Mechanism note (verified against code):** this repo has **no version-gated migration
runner**. `SCHEMA_VERSION` in `db.py` is a vestigial constant and the `schema_version`
table is not read/written. Schema is applied by re-running `SCHEMA_SQL`
(`CREATE TABLE IF NOT EXISTS`) on every `connect()`, then by hand-written **idempotent**
`_migrate_*` methods in `Database._ensure_schema` that `PRAGMA table_info` then
`ALTER TABLE` (see `_migrate_add_thinking_column`). `migrations.py` is the legacy
JSON→SQLite importer and is **not** the place for this. We follow the existing pattern:

1. Add `practice_events` (+ indexes) to `SCHEMA_SQL` in `schema.py` — created
   automatically on connect, idempotently.
2. Add `_migrate_add_interview_date()` to the `_ensure_schema` chain in `db.py`:
   `PRAGMA table_info(user_profiles)`; if `interview_date` missing,
   `ALTER TABLE user_profiles ADD COLUMN interview_date TEXT`. Safe to re-run.
3. Add `_migrate_seed_practice_events()` to the chain: **only if `practice_events` is
   empty** (idempotency guard), backfill from existing `quest_completions`:
   - one `solve` event per completion using `completed_at`
     (`success`, `time_minutes`, `hints_used` copied from the row);
   - one `review` event where `review_count > 0` using `last_reviewed`. Its pass/fail is
     unknowable from stored data, so seed `success=1` (documented assumption).
   - **Known limitation (documented, accepted):** only the most recent historical
     review can be seeded — earlier reviews were never stored, so they cannot be
     recovered. From ship date forward, every event is logged in full.

The legacy one-off `migrate_remove_gamification_v3` (which recreates `user_profiles`
with a fixed column set) is **not** in the connect path, so it cannot drop the new
column during normal operation.

## 5. Event Write Points

Append-only; existing snapshot logic is untouched in both tools.

| When | Where | Event written |
|------|-------|---------------|
| Fresh solve (fires once per problem; re-completions are rejected) | `complete_quest` in `dsa_coach/tools/session_quest.py`, right after `upsert_quest_completion` | `event_type='solve'`, `event_date=now`, `success`, `time_minutes`, `hints_used` |
| Every spaced-repetition review | `record_review` in `dsa_coach/tools/progress_review.py`, right after `upsert_quest_completion` | `event_type='review'`, `event_date=now`, `success` (`False` = "went wrong") |
| One-time backfill | migration (see §4.3) | seeded `solve` + latest `review` |

Explicitly **not** write points: `start_quest` (starting ≠ doing) and `get_hint`.

## 6. Code Modules

### 6.1 Storage (`dsa_coach/storage/`)
- `schema.py`: add the `practice_events` table definition (+ indexes) to `SCHEMA_SQL`.
- `db.py`: add `_migrate_add_interview_date()` and `_migrate_seed_practice_events()` to
  the `_ensure_schema` chain (idempotent, per §4.3). **Not** `migrations.py`.
- `models.py`: add `PracticeEvent` Pydantic model; add `interview_date: str | None` to
  `UserProfile`.
- `db_quests.py` (async `Database`): `add_practice_event(...)`,
  `get_practice_events(user_id, since=None)`.
- `db_profiles.py`: extend `get_or_create_profile` SELECT/INSERT to map the new column;
  add a **dedicated** `get_interview_date()` / `set_interview_date()` (do **not** route
  through the blanket `update_profile`, which other call sites use and would clobber it).
- `sync.py` (`SyncDatabase`): mirror the new reads/writes for dashboard use
  (`get_practice_events`, `get_interview_date`, `set_interview_date`).

### 6.2 Domain (`dsa_coach/domain/` — new package, pure logic, no I/O)
The architecture rules reference `domain/` for pure business logic; it does not exist
yet and is created here.
- `readiness.py`:
  - `classify_review_urgency(due_date, today) -> 'overdue' | 'due_today' | 'upcoming'`.
  - `compute_readiness(slices, patterns, overdue_count) -> int` — an **explicit,
    transparent** formula (e.g. weighted slice coverage + share of mastered patterns,
    minus a penalty for overdue reviews), not the current opaque threshold hack. Always
    surfaced in the UI labelled "(estimate)". Pure and testable.
  - `pace_needed(remaining_problems, days_left) -> float | None`.
  No printing, no env reads, no DB — unit-testable in isolation.

### 6.3 Web data (`dsa_coach/web/data.py`)
Add aggregators (existing functions untouched):
- `get_countdown(db)` → days left + target readiness, or `None` if no interview date.
- `get_review_queue(db)` → due reviews bucketed by urgency via the domain classifier.
- `get_practice_matrix(db, window_days=21)` → `{patterns: [{pattern, problems: [{name,
  status, first_solved, cells: {date: event_summary}}]}], days: [...]}`.
  - **Rows** = all `fast_track` curriculum problems (from `load_all_problems()`, same
    source the current dashboard uses), grouped by pattern. Not-started problems are
    included as empty rows.
  - **`cells`** come from `practice_events` (what happened on each day in the window).
  - **`first_solved`** = summary marker (e.g. "solved 40d ago") so problems solved
    before the window still read as done rather than blank.
  - **`status`** (the row dot: overdue / due_today / upcoming / done / todo) is the
    *current review state*, derived from `quest_completions` via the same domain
    classifier the review queue uses — so the matrix dot and the Command Center queue
    never disagree.

### 6.4 Dashboard (`dsa_coach/web/dashboard.py`)
- Split into two `st.tabs([...])`.
- Command Center: countdown banner (or "set interview date" prompt), readiness, review
  queue with traffic-light styling, weakest patterns, slice coverage.
- Practice Matrix: the all-problems grid (with the slice/pattern/status filters carried
  over from the old problem list); a date picker that persists `interview_date`.

## 7. Edge Cases & Error Handling
- **No interview date** → Command Center shows a "Set your interview date" prompt
  instead of the countdown; everything else renders.
- **No events yet** → matrix shows a friendly empty state.
- **Matrix window** → default last 21 days (named constant), horizontal scroll, grouped
  by pattern.
- **Not-started problem** → still a row, with empty cells and `todo` status (mirrors an
  unchecked Excel row).
- **Problem solved before the window** → row shows no in-window cells but is marked done
  via the `first_solved` summary + status dot, so it never reads as "not done."
- **Large grid** → ~85 problems × 21 days; grouped by pattern with horizontal scroll.
  Acceptable (the user's Excel already listed all problems); revisit only if slow.
- Existing empty-state handling in `data.py` is preserved.

## 8. Testing (TDD — tests written first)
Per project rules: tests live in `tests/` mirroring source; use temp-DB fixtures; never
touch `coach.db`; mock side effects.

- **Migration** (`tests/storage/`): must start from a **pre-migration DB** (old schema
  with no `practice_events` table and no `interview_date` column) to actually exercise
  the `ALTER`/seed path — a fresh temp DB built from current `SCHEMA_SQL` already
  includes them and would not test the migration. Assert: idempotent (re-connect twice);
  **preserves all existing `quest_completions` / profile rows**; seeds `solve` + latest
  `review` correctly; re-running does not duplicate seeded events.
- **Event logging** (`tests/tools/`): `complete_quest` appends exactly one `solve`;
  `record_review` appends exactly one `review` (incl. `success=False`); existing return
  values and `quest_completions` updates unchanged.
- **Domain** (`tests/domain/test_readiness.py`): urgency buckets at boundaries; pace
  math; readiness on representative inputs. Pure, no DB.
- **Web data** (`tests/web/test_data.py`): matrix shape and review-queue bucketing
  against a temp DB.
- **Interview date**: persistence round-trip via `SyncDatabase`.

### Regression checklist (manual, per project rules)
- `pytest` fully green before starting and after finishing.
- `python coach.py` still starts the agent.
- `python coach.py dashboard` still opens; existing metrics, pattern table, due
  reviews, and activity heatmap still render; every problem is still listed (now inside
  the Practice Matrix).
- A solve and a review through the agent still update `quest_completions` and progress
  exactly as before (now *also* writing an event).

## 9. Explicitly Out of Scope (YAGNI)
- No changes to the agent/LLM flow; no new agent tools; no `quests.json` changes.
- No editing of progress from the dashboard (stays read-only; the coach writes data).
- Readiness is a simple, explicit, labelled estimate — no elaborate predictive modeling.
- No multi-user support (single `user_id="default"` as today).

## 10. Delivery Order (de-risks the 15-day timeline)

Ship in two increments so value lands early even if the second slips:

1. **Increment 1 — Command Center.** Interview-date column + setter, review-queue
   bucketing, readiness, countdown, weakest patterns, slice coverage. Usable
   immediately; needs no event log.
2. **Increment 2 — Practice Matrix.** `practice_events` table + migration/backfill,
   event writes in the two tools, matrix aggregator + grid tab.

Each increment is independently shippable and independently reversible.
