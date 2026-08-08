# Mark progress from the dashboard

## Goal

Today progress can only be recorded through the agent's `complete_quest` and `record_review`
tools. This adds the same capability to the Streamlit dashboard, so a user can mark a first-time
solve or record a spaced-repetition review result without starting the agent — without
duplicating the business rules that govern scheduling, derived stats, and milestones.

## Requirements

- Mark both first-time solves and review pass/fail results from the dashboard (not review-only,
  not solve-only).
- Controls live inline, next to the data they affect: Pass/Fail buttons on the existing review
  queue card, and a small "log a solve" form near the problem list — no new tab.
- Marking a solve is a single click by default; time/hints are optional extra detail, not a
  required form.
- The dashboard and the agent must never disagree about scheduling cadence, derived progress, or
  milestones. There is exactly one implementation of those rules.

## Current state

Both agent tools write to four tables, in this order, and any dashboard write must do exactly the
same:

- `quest_completions` — source of truth (includes `next_review_in` scheduling)
- `practice_events` — append-only history that feeds the Practice Matrix cells
- `pattern_progress` — derived stats refresh (`get_derived_pattern_stats`) + mastery flag
- `daily_logs` — activity/streak counters (solve path only)

The dashboard is read-only today except the interview-date picker in
`dsa_coach/web/dashboard.py` (`render_matrix_header`), which already writes via `SyncDatabase` —
the precedent this design follows.

The Practice Matrix is rendered as raw HTML via `st.markdown`, so interactive widgets cannot live
inside its cells. Controls must live in native Streamlit components near the matrix, not inside
it.

## Architecture

```mermaid
flowchart TD
    Agent["Agent tools\ncomplete_quest / record_review"] --> Service
    Dashboard["Streamlit dashboard\nbuttons + solve form"] --> Actions["web/actions.py\nopens SyncDatabase"]
    Actions --> SyncWrap["SyncDatabase.record_solve\nSyncDatabase.record_review_result"]
    SyncWrap --> Service["services/progress_recorder.py\nrecord_solve / record_review_result"]
    Service --> DB[("coach.db\nquest_completions, practice_events,\npattern_progress, daily_logs")]
```

The dashboard passes an explicit `quest_id` (the canonical `problem_id` it already has in
`data["problems"]`), so it needs none of the agent's session state. This is the key property that
makes extraction safe: the recording core never depended on the session in the first place — only
the *lookup of which quest is active* did.

## Approaches considered

1. **Extract a shared recording service, both callers use it (chosen).** One implementation of
   the rules. Agent tools become thin wrappers; the dashboard gets a new sync action layer on top
   of the same service. Moderate, reversible refactor of two existing tool functions.
2. **Dashboard-only helper that reimplements the rules on `SyncDatabase` directly.** Smallest
   diff, zero risk to agent behavior, but duplicates ~120 lines of scheduling/derived-stats/
   milestone logic that is guaranteed to drift from the agent's copy over time.
3. **Dashboard calls the agent tool functions directly.** Not viable: `complete_quest` reads the
   quest from *agent session state*, which the dashboard doesn't have, and pulls in agent-only
   hooks (note suggestions) that don't belong in a UI action.

Approach 1 is the only one that keeps `coach.db` semantics single-sourced.

## Design

### 1. Shared service — `dsa_coach/services/progress_recorder.py`

New `dsa_coach/services/` package (coordinates DB writes + curriculum lookups + domain
scheduling — doesn't belong in pure `domain/` or agent-facing `tools/`).

```python
@dataclass
class SolveOutcome:
    quest_id: str
    title: str
    pattern_id: str
    pattern_progress: int
    already_completed: bool
    milestone_awarded: dict | None
    total_quests_completed: int

@dataclass
class ReviewOutcome:
    quest_id: str
    pattern_id: str
    review_count: int
    next_review_in_days: int
    next_review_date: str

async def record_solve(
    db, user_id, quest_id, *, success=True, time_minutes=None, hints_used=0,
    mode="fast_track",
) -> SolveOutcome | None: ...

async def record_review_result(
    db, user_id, quest_id, *, success=True, hints_used=0,
    next_review_in_days=None,
) -> ReviewOutcome | None: ...
```

Both return `None` when the quest cannot be resolved (unknown id for solve; no completion record
for review), so callers (tool wrapper or dashboard action) format their own error/absence
handling instead of the service raising or returning a `ToolResult`-shaped payload it has no
business knowing about.

`record_solve` takes the body of `complete_quest`
(`dsa_coach/tools/session_quest.py` lines ~320-459) verbatim: canonical quest-id resolution, the
re-completion guard, the `QuestCompletion` insert (`next_review_in=1`),
`add_practice_event(event_type="solve")`, curriculum-refreshed `quests_total`, derived stats via
`get_derived_pattern_stats`, `upsert_pattern_progress`, `upsert_daily_log`, and the mastery
milestone hook at `MASTERY_THRESHOLD`.

`record_review_result` takes the body of `record_review`
(`dsa_coach/tools/progress_review.py` lines ~145-221), including `_resolve_review_deadline`
(moved in — nothing else imports it) and the `next_review_interval` cadence calculation.

### 2. Thin agent tools

`complete_quest` keeps only agent-specific concerns: resolving the quest from
`session.current_quest`, calling `record_solve`, clearing `session.current_quest`,
`ToolLogger` calls, the note-suggestion hook (`should_create_note` — produces mentorship text
only the agent delivers), and `ToolResult` formatting.

`record_review` becomes a near pass-through: validate `next_review_in_days >= 0`, call
`record_review_result`, format the `ToolResult`.

Two existing asymmetries are preserved as-is rather than "fixed", so behavior does not change:

- `record_solve` awards a `pattern_mastered` milestone; the review path only flips the `mastered`
  flag without a milestone.
- Only the solve path writes `daily_logs`.

### 3. Sync access — `dsa_coach/storage/sync.py`

Two new methods following the file's existing `self._run(...)` wrapper pattern exactly:

```python
def record_solve(self, user_id, quest_id, *, success=True, time_minutes=None, hints_used=0)
def record_review_result(self, user_id, quest_id, *, success=True, hints_used=0, next_review_in_days=None)
```

### 4. Dashboard action layer — `dsa_coach/web/actions.py`

The seam the UI calls, testable without Streamlit:

```python
def mark_solved(quest_id, *, time_minutes=None, hints_used=0, user_id="default", db_path=None) -> SolveOutcome | None
def mark_reviewed(quest_id, *, success=True, hints_used=0, user_id="default", db_path=None) -> ReviewOutcome | None
```

Each opens `SyncDatabase(db_path)` as a context manager, mirroring `get_dashboard_data`. The
optional `db_path` exists purely so tests can point at a `tmp_path` database instead of the real
`coach.db`.

### 5. Dashboard UI — `dsa_coach/web/dashboard.py`

**Review Pass/Fail**, in the review-queue card of `render_command_center`: each existing
`st.caption(...)` row becomes `st.columns([6, 1, 1])` — the caption, then a ✅ button and a ❌
button, keyed `f"rev_ok_{quest_id}"` / `f"rev_no_{quest_id}"`. Clicking calls
`mark_reviewed(quest_id, success=...)`, shows `st.toast(...)`, then `st.rerun()`.

**Solve form**: a new `render_log_solve(data, key_prefix)` inside `st.expander("Log a solve")` —
an `st.selectbox` over `data["problems"]` filtered to `status == "Todo"`, labelled
`"{problem_name} — {pattern_name}"`; an optional-details block (`st.number_input` for time and
hints) that stays collapsed by default; and a "Mark solved" button that calls `mark_solved(...)`,
toasts (including the mastery milestone message when one is awarded), then `st.rerun()`. Rendered
from both `render_command_center` and `render_matrix_tab`; `key_prefix` keeps widget keys unique
across the two call sites.

`st.rerun()` is required, not cosmetic: `main()` calls `get_dashboard_data()` once per script run,
before the render functions read button state. Without a rerun the page would keep displaying
pre-write data until the next natural interaction.

## Testing

- `tests/services/test_progress_recorder.py` — solve writes all four tables; re-solve returns
  `already_completed` without double counting; milestone awarded when crossing 80%; review
  increments `review_count` and appends a `review` event; explicit `next_review_in_days` wins
  over the automatic cadence; unknown quest returns `None`. Uses the `Database`-on-`tmp_path`
  fixture pattern from `tests/tools/test_complete_quest_idempotent.py`.
- `tests/web/test_actions.py` — `mark_solved` / `mark_reviewed` end-to-end against a `tmp_path` db
  via `db_path`.
- `tests/web/test_dashboard.py` — extend `FakeStreamlit` with a `button_returns` map (so a named
  button can be made to return `True`), plus `rerun()` and `toast()` recorders. Assert the review
  buttons render per queue row, clicking one calls a monkeypatched `mark_reviewed` with the right
  `quest_id`/`success`, and the solve form calls `mark_solved`.
- Regression safety: `tests/tools/test_complete_quest_idempotent.py`,
  `test_record_review_cadence.py`, `test_event_logging.py`, `test_progress_consistency.py`,
  `test_redeemable_progress.py` must pass unchanged — they are the contract that the extraction
  preserved behavior.

## Verification

- `pytest` (full suite green, existing tool tests unchanged)
- `ruff check . --fix && ruff format . && mypy dsa_coach/`
- Manual: `python coach.py dashboard` — mark a review Pass and a solve, confirm the matrix cell,
  streak, and readiness update; `python coach.py` still starts the agent and `complete_quest` /
  `record_review` still work there too.

## Out of scope

No schema changes (all four tables already exist; no migration needed). No editing or deleting
past events from the dashboard.
