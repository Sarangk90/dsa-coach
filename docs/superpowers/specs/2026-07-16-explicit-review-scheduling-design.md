# Explicit review-date override — design

Date: 2026-07-16
Status: approved for planning

## Problem

Spaced-repetition review timing is currently fully automatic: `record_review` always
computes the next interval via `dsa_coach.domain.review_scheduling.next_review_interval`
(interview-aware cadence: compressed window during the interview run-up, else the
`REVIEW_INTERVALS` ladder `[1, 3, 7, 14, 30]`). There is no way for the student to say
"actually, let's do this one again tomorrow" or "push this to next week" — the cadence
always wins.

## Goals

- Keep the automatic cadence as the **default** behavior — no change when the student
  doesn't ask for anything specific.
- Let the student explicitly control the next review date in two situations:
  1. Right when they finish a review (`record_review`).
  2. Independently, without doing the review right now (snoozing/pulling forward a
     due or upcoming item).
- No schema changes, no new dependencies, no change to the meaning of existing fields.

## Non-goals

- Absolute calendar-date input (e.g. "July 20th", "next Monday") is out of scope for
  this iteration — see "Why relative days" below.
- No change to how the automatic cadence itself is computed.
- No dashboard (Streamlit) UI for this — the dashboard is read-only display; all
  mutations go through the agent, matching the existing architecture.
- No literal exposure of the student's `interview_date` (or exact days-left) in the
  LLM context — `_compute_interview_mode`'s existing band-only, v2-only behavior is
  unchanged. Only today's date is added (see "Date grounding" below); richer
  interview-date grounding is a separate future concern if it turns out to be needed.

## Why relative day-counts, not absolute dates

No literal "today's date" is ever injected into the LLM's context anywhere in this
app (checked `dsa_coach/ai/student_context.py`, `dsa_coach/agent/sdk_agent.py`, and the
static system prompts). The interview-timeline logic in `student_context.py` computes
"days until interview" in Python and hands the model a pre-computed line — it never
asks the model to do date arithmetic itself.

Asking the model to emit an absolute ISO date (e.g. for "tomorrow") means trusting it
to know what "today" is, which isn't guaranteed. A relative day-count ("1" for
tomorrow, "4" for "in 4 days") is something the model can always get right regardless
of what date it believes today is. It also matches the vocabulary already returned by
`record_review` (`next_review_in_days` key in its `ToolResult.data`), so no new
concept is introduced.

## Date grounding: inject today's date into context

While confirming the "why relative days" reasoning above, we verified there is
currently **no** literal date grounding anywhere in the LLM's context — not just
"today," but the student's `interview_date` itself is never handed to the model
raw either:

- **v1** (`system_prompt.py`, the default): `<interview_timeline>` is a static,
  generic band table ("**>8 weeks out:** Deep learning mode...") with no actual
  data merged in — the model has no way to know which band applies to this
  student, or what today even is.
- **v2** (opt-in): `student_context.py::_compute_interview_mode()` computes
  days-left **in Python** (`date.today()`) and injects only the resulting
  categorical line (e.g. `"INTERVIEW MODE: 4-8 weeks out → BALANCED..."`) — the
  literal interview date, exact days-left, and today's date are still never
  given to the model as raw values.

Relative day-counts (`next_review_in_days`) sidestep this for simple phrasing
("tomorrow", "in 4 days") — no date awareness needed. But anything
calendar-flavored ("next Monday", "the day before my interview") would need the
model to know today's date. Scope for this iteration (confirmed with the user):
add **today's date only** — leave `_compute_interview_mode`'s band-only,
v2-only behavior exactly as it is (no literal interview-date exposure; that's a
separate future concern if it turns out to be needed).

**Change:** `dsa_coach/ai/student_context.py::build_student_context()` prepends
one line to its returned context string, unconditionally (both v1 and v2, since
the function is shared and the line is generally useful, not prompt-version
specific):

```python
def _format_today_line(today: date | None = None) -> str:
    """One-line date grounding for the LLM (no other literal date exists in
    context otherwise). `today` is injectable for deterministic testing."""
    d = today or date.today()
    return f"Today: {d.isoformat()} ({d.strftime('%A')})"
```

Inserted as the first line of the context, e.g.:

```
Today: 2026-07-16 (Thursday)

## YOUR STUDENT: {profile.name}
...
```

No change to `_compute_interview_mode` or any other existing formatting
function — purely additive.

**Tests:** unit test for `_format_today_line` (default + injected `today`);
assert `build_student_context()`'s output contains a `"Today: "` line.

## Data model

No schema changes. `QuestCompletion.next_review_in` (int, days) keeps its existing
meaning: due date = `(last_reviewed or completed_at).date() + next_review_in days`
(see `dsa_coach/domain/readiness.py::review_due_date`, mirrored in
`QuestMixin.get_due_reviews`).

The override parameter, `next_review_in_days`, is always **relative to today** — not
relative to whatever anchor (`last_reviewed`/`completed_at`) the DB stores, which may
be in the past for an overdue item. Two call sites need this translated differently:

- **`record_review`**: the anchor becomes "now" in the same call (it sets
  `last_reviewed = datetime.now()`), so `next_review_in_days` maps directly onto the
  stored `next_review_in` field — no conversion needed.
- **`reschedule_review`** (new tool, no review is being recorded): the anchor is
  whatever it already was, possibly in the past. A new pure helper converts
  "N days from today" into the anchor-relative value the DB stores:

```python
def anchor_relative_interval(days_from_today: int, anchor: date, today: date) -> int:
    """Convert a caller-facing 'N days from today' into the DB's anchor-relative
    `next_review_in` value (anchor = last_reviewed or completed_at).

    Example: an item was last reviewed 3 days ago (anchor) and is overdue by
    2 days. Asking to push it to "1 day from today" (today - anchor = 3) means
    the stored interval must become 3 + 1 = 4 so the due-date formula
    (anchor + next_review_in) lands on tomorrow.
    """
    return (today - anchor).days + days_from_today
```

Lives in `dsa_coach/domain/review_scheduling.py`, next to `next_review_interval` and
`distribute_first_pass` — pure, no I/O, unit-testable in isolation (matches the
module's existing docstring/contract).

## Tool changes

### `record_review` (modified)

New optional parameter: `next_review_in_days: int | None = None`.

- If `None` (default): unchanged behavior — `next_review_interval(...)` computes the
  interval as today.
- If given: validate `next_review_in_days >= 0` (0 = due again today); if negative,
  return `ToolResult(success=False, error=...)` without writing anything. Otherwise
  set `completion.next_review_in = next_review_in_days` directly, **skipping**
  `next_review_interval()` entirely — including its "failed review → 1 day" shortcut.
  Explicit intent wins even on a failed review (the student decides when to see it
  again, not the algorithm).
- Everything else about `record_review` is unchanged: `review_count` still
  increments, `last_reviewed` still set to now, the practice event is still logged,
  pattern-progress stats still recompute the same way.
- Result payload shape unchanged (`next_review_in_days`, `next_review_date` in
  `data`; `message` still states the next-review interval).

### `reschedule_review` (new tool)

```python
@tool(
    name="reschedule_review",
    description=(
        "Move a quest's next spaced-repetition review to a different number of "
        "days from today, WITHOUT recording that a review happened. Use this when "
        "the student wants to push a due or upcoming review earlier or later (e.g. "
        "'let's do two-sum again tomorrow instead' or 'push this to next week') - "
        "not after they've actually practiced it (use record_review for that)."
    ),
    category="consolidated",
)
async def reschedule_review(
    db: Database,
    quest_id: str,
    next_review_in_days: int,
    user_id: str = "default",
) -> ToolResult:
    ...
```

Behavior:
- Resolve `quest_id` via `_resolve_canonical_quest_id` (same as `record_review`).
- Look up the completion; if missing, `ToolResult(success=False, error="Quest '...' not found in completions")` (same shape/wording as `record_review`'s existing not-found error, for consistency).
- Validate `next_review_in_days >= 0`; negative → error, no write.
- `anchor = (completion.last_reviewed or completion.completed_at).date()`
- `completion.next_review_in = anchor_relative_interval(next_review_in_days, anchor, date.today())`
- `db.upsert_quest_completion(completion)` — **only** `next_review_in` changes.
  `review_count`, `last_reviewed`, `completed_at` are untouched.
- **No** practice event is logged (`add_practice_event` is not called) — nothing was
  practiced, so the practice-history matrix shouldn't show an event.
- Return `ToolResult(success=True, data={"quest_id", "next_review_in_days", "next_review_date"}, message=f"Next review for {quest_id} moved to {next_review_date} ({next_review_in_days} day(s) from today).")`.
  `next_review_date` is `date.today() + timedelta(days=next_review_in_days)`, purely
  for display (equivalent to `anchor + next_review_in` by construction).

Lives in `dsa_coach/tools/progress_review.py` next to `record_review` (same category
of concern: spaced-repetition scheduling), re-exported from `consolidated.py`.

## Workflow wiring

`reschedule_review` is added to `UNIVERSAL_TOOLS` in `dsa_coach/agent/workflows.py`
(available in every session mode) — the student may want to reschedule mid-practice,
not only during a dedicated review session.

## Documentation updates

Both are static, hand-maintained catalogs that will drift if not updated (the file
comment in `system_prompt_v2.py` notes this exact catalog already drifted once before
for v1):

- `CLAUDE.md`: `progress_review.py` tool count 4 → 5 (list `reschedule_review`);
  `### Consolidated Tools` "Progress (2)" → "(3)", add `reschedule_review`; total
  tool count 13 → 14 (two locations: the `dsa_coach/tools/` bullet and the
  `### Consolidated Tools` heading).
- `dsa_coach/ai/system_prompt.py` (v1, the default prompt): `<available_tools>` block
  — "You have 13 consolidated workflow tools" → 14; `**Progress (2):**` → `(3)`, add
  a `reschedule_review` bullet.
- `dsa_coach/ai/system_prompt_v2.py` needs **no** change — it already dropped the
  hand-maintained per-tool catalog in favor of relying on each tool's own
  `description` (see its module docstring).

## Testing plan (written before implementation, per project TDD rule)

- `tests/ai/test_student_context_v2.py` (existing file for `student_context.py`
  unit tests, name notwithstanding — it already covers non-v2-gated helpers like
  `_compute_scaffolding_tier`): unit test for `_format_today_line` (default
  `today` + injected `today`); assert `build_student_context()`'s output
  contains a `"Today: "` line, regardless of `COACH_PROMPT_V2`.
- `tests/domain/test_review_scheduling.py`: unit tests for `anchor_relative_interval`
  — anchor is today (offset passes through unchanged), anchor is in the past/overdue
  (offset adds the make-up days), zero offset (due today).
- `tests/tools/test_consolidated_regressions.py` or
  `tests/tools/test_record_review_cadence.py`: `record_review` with an explicit
  `next_review_in_days` override on both a successful and a failed review (asserting
  it bypasses the normal cadence and the failure shortcut); negative override
  rejected with no DB write.
- New `tests/tools/test_reschedule_review.py`:
  - quest not found → error, no write.
  - never-reviewed completion (anchor = `completed_at`) → due date lands correctly.
  - previously-reviewed, overdue completion (anchor = `last_reviewed`, in the past) →
    due date still lands on `today + next_review_in_days`, `review_count` and
    `last_reviewed` unchanged.
  - negative `next_review_in_days` → error, no write.
  - no practice event is recorded as a side effect.

## Open questions / risks

None outstanding — scope, parameter shape, and mode availability were confirmed with
the user during brainstorming. This is an additive, backward-compatible change: no
existing call site passes the new optional parameters, so default behavior for all
current tests and usage is unchanged.
