# Interview Review Rescheduling (Phase 1): Pull Spaced Reviews Into the Run-Up

**Date:** 2026-06-07
**Status:** Approved design (pre-implementation), revised v2
**Context:** User (Sarang) has an interview on **Jun 29, 2026**. Spaced-repetition has
pushed reviews far into the future: of 32 completed problems, `next_review_in` is `14`
for 12 problems and `30` for 11, and **17 problems next come due *after* the interview**
— so they would never be reviewed in time. Root cause: the user crammed many reviews
together in the last 4–5 days, so `record_review` advanced them to the `14`/`30`-day
intervals even though they were not actually reviewed on schedule.

This is **Phase 1**: a minimal, fast fix that pulls all existing reviews into the
run-up and keeps future reviews inside the window. A full **capacity planner** (even
daily targets across *all* problems, including unsolved) is **Phase 2** — explicitly out
of scope here, but the Phase 1 scheduling module is designed so Phase 2 reuses it.

---

## 1. Decisions (from brainstorming)

- **Review everything.** Do **not** use `pattern_progress.progress` / `mastered` to
  prioritize or skip — those are just coverage math (`done/total`), not real recall. All
  32 completed problems get rescheduled.
- **Order:** curriculum order (foundations → advanced):
  `arrays_hashing → two_pointers → sliding_window → binary_search → recursion → trees →
  graphs`.
- **Layout:** even-ish first-pass count per day, splitting a large pattern across
  consecutive days when needed to keep daily first-pass counts steady.
- **Scope:** minimal reschedule (no new table, no engine rewrite). Accept that *total*
  daily load is peaky mid-window (see §6) — the planner that makes it truly even is
  Phase 2.
- **Window:** schedule into **Jun 8 → Jun 20**; **Jun 21 → Jun 29** stays a buffer for
  random / interleaved practice (untouched).

### Non-goals (Phase 1)
- No capacity planner / explicit multi-pass schedule / daily targets (Phase 2).
- No scheduling of *unsolved* problems (e.g. `dynamic_programming` 0/19) — new learning,
  Phase 2.
- No schema change, no dashboard/UI change, no `quests.json` change.

---

## 2. Key dates & constants

- **Interview date:** `2026-06-29` (corrects the stale `2026-06-15` in
  `user_profiles.interview_date`).
- **Review deadline:** `2026-06-20` — last day structured reviews may land. Derived as
  `interview_date − INTERVIEW_REVIEW_BUFFER_DAYS`, `INTERVIEW_REVIEW_BUFFER_DAYS = 9`
  (Jun 29 − 9 = Jun 20). Bump to `10` for Jun 19.
- **First-pass window:** `Jun 8 … Jun 13` (6 days); `Jun 14 … Jun 20` absorbs
  reappearances.
- **Window cadence:** `WINDOW_REVIEW_INTERVALS = [2, 4, 6]` (new constant).
- **Normal cadence (unchanged):** `REVIEW_INTERVALS = [1, 3, 7, 14, 30]`.

(Today is Sun Jun 7, 2026. The dated calendar below assumes the script runs today; the
real plan is computed at run time — see §5.)

---

## 3. How scheduling works today (constraints we build on)

There is **no scheduled-date column**. A review is "due" when, in
`QuestMixin.get_due_reviews` (and the identical `review_due_date` helper used by the
dashboard's review queue and practice matrix — verified, so all read paths agree):

```
date(COALESCE(last_reviewed, completed_at), '+' || next_review_in || ' days') <= today
```

A problem's due date is therefore fully determined by `(last_reviewed | completed_at)` +
`next_review_in`. To place a review on a target day `D`: set `last_reviewed = today`,
`next_review_in = (D − today).days`.

`record_review` currently does, on success:
`review_count += 1; next_review_in = REVIEW_INTERVALS[min(review_count, 4)]` — this is
what advanced crammed problems to 14/30 days.

`pattern_progress.next_review` is **vestigial** (written, never read for due logic or
display) — left untouched.

`review_count` and `last_reviewed` on `quest_completions` are **caches**; the
authoritative per-event history is the append-only `practice_events` table. So resetting
`review_count` / overwriting `last_reviewed` during the reschedule **loses no data** —
every solve/review event remains in `practice_events`.

---

## 4. Architecture

Pure math in one module; the script and the agent tool both call it. No schema change —
reuse `last_reviewed`, `next_review_in`, `review_count`.

```
dsa_coach/domain/review_scheduling.py   (NEW, pure: no I/O, DB, env, or print)
    ├─ distribute_first_pass(...)    → quest_id -> first_review_date
    └─ next_review_interval(...)     → int (days), interview-aware

dsa_coach/constants.py               (+ WINDOW_REVIEW_INTERVALS, INTERVIEW_REVIEW_BUFFER_DAYS)
dsa_coach/tools/progress_review.py   (record_review uses next_review_interval)
scripts/reschedule_reviews.py        (NEW: one-time; backup + --dry-run + --apply)
```

`complete_quest` is **unchanged** (it already sets `next_review_in = 1` = review
tomorrow; reappearance logic lives entirely in `record_review`).

### 4.1 `distribute_first_pass(ordered_completions, start_day, n_days)`
Pure. Input: completions already sorted in **curriculum order** (grouped by pattern), a
`start_day` (= today + 1), and `n_days` (first-pass span, default 6). Output:
`dict[quest_id, date]`.

Logic: compute even per-day targets (`base = total // n_days`, first `total % n_days`
days get +1), then walk problems in order, filling each day up to its target — splitting
a pattern across consecutive days only when a day fills. Deterministic.

**Phase 2 seam:** this is the special case "one pass, fixed day count." Phase 2 will add
a sibling `distribute_by_capacity(items, day_window, per_day_target, passes, min_gap)`
in the same module that lays out *explicit multi-pass* schedules for all problems; the
even-fill + group-split core here is the reusable primitive.

### 4.2 `next_review_interval(review_count, success, today, deadline)`
Pure. Returns the next `next_review_in` in days. **Order of checks matters** (fixes the
v1 bug):

1. `success is False` → **return `1`** (retry tomorrow; never capped — a failed problem
   must reappear regardless of deadline).
2. `today >= deadline` (run-up over) → normal:
   `REVIEW_INTERVALS[min(review_count, len−1)]`.
3. else (in run-up, so `days_to_deadline = (deadline − today).days >= 1`):
   - `idx = min(max(review_count − 1, 0), len−1)` over `WINDOW_REVIEW_INTERVALS` →
     `2, 4, 6` for review_count `1, 2, 3+`. (`record_review` increments `review_count`
     **before** calling, matching current ordering.)
   - **Graduate, don't clamp:** if `interval > days_to_deadline`, the problem has had its
     run-up passes — fall back to `REVIEW_INTERVALS[min(review_count, len−1)]` (pushes it
     past the deadline / into normal cadence) **instead of pinning it onto the deadline
     day**. This avoids the v1 deadline pileup (§6). Otherwise return `interval`.

### 4.3 Runtime deadline resolution
`record_review` reads `interview_date` via the existing `db.get_interview_date(user_id)`
and computes `deadline = interview_date − INTERVIEW_REVIEW_BUFFER_DAYS`. If
`interview_date` is **unset → fall back to today's normal cadence** (no behavior change
for `test_tool_user` or future state).

---

## 5. One-time reschedule script (`scripts/reschedule_reviews.py`)

Sync, uses `SyncDatabase` (matches `scripts/hydrate_test_data.py` / `cleanup_db.py`).

Steps:
1. **Set interview date**: `--interview-date` (default `2026-06-29`) →
   `db.set_interview_date`.
2. **Backup**: copy `coach.db` → `coach.db.bak-YYYYMMDD-HHMMSS` before any write.
3. Read all completions for `user_id="default"`; sort into curriculum order (pattern
   order from `quests.json`, then stable within pattern).
4. `plan = distribute_first_pass(completions, start_day=today+1, n_days=6)`.
5. For each completion: `last_reviewed = today`, `next_review_in =
   (plan[quest_id] − today).days`, `review_count = 0`.
6. Default mode **`--dry-run`**: print (a) the per-day first-pass schedule, (b) the
   **projected total daily load** (first pass + on-time reappearances, simulated via
   `next_review_interval`) so the user sees what each day holds, and (c) before/after
   `next_review_in` per problem. Writes nothing. `--apply` performs the writes (after the
   backup).
7. Idempotent; re-running recomputes the same plan. Runtime-relative: if run after the
   deadline it degrades to a no-op-ish normal schedule. Run with the app/dashboard closed
   (SQLite write lock).

Does **not** write `practice_events` (no real review happened) and does **not** touch
`completed_at`.

---

## 6. Resulting schedule (computed)

First-pass (even, curriculum order, splitting large patterns), Jun 8–13:

| Date | Day | First-pass problems | Count |
|------|-----|---------------------|-------|
| Jun 8 | Mon | arrays_hashing×5, two_pointers×1 | 6 |
| Jun 9 | Tue | two_pointers×4, sliding_window×2 | 6 |
| Jun 10 | Wed | sliding_window×1, binary_search×3, recursion×1 | 5 |
| Jun 11 | Thu | recursion×2, trees×3 | 5 |
| Jun 12 | Fri | trees×4, graphs×1 | 5 |
| Jun 13 | Sat | graphs×5 | 5 |

Projected **total** daily load (first pass + on-time `[2,4,6]` reappearances, graduate
rule applied):

| Jun | 8 | 9 | 10 | 11 | 12 | 13 | 14 | 15 | 16 | 17 | 18 | 19 | 20 |
|-----|---|---|----|----|----|----|----|----|----|----|----|----|----|
| reviews | 6 | 6 | 11 | 11 | 10 | 10 | 11 | 11 | 5 | 5 | 5 | 5 | 6 |

~102 review events total. **Accepted limitation:** load peaks ~11/day mid-window because
reappearances stack; the one-time script can only place the *first* pass, not an
evenly-capped multi-pass schedule. Flattening this is Phase 2 (capacity planner). The
dry-run surfaces these exact numbers so there are no surprises.

---

## 7. Testing (TDD — tests first)

`tests/domain/test_review_scheduling.py` (pure, no DB):
- `distribute_first_pass`: curriculum order preserved; even per-day counts (±1); a large
  pattern splits across consecutive days; every problem assigned within the window;
  deterministic.
- `next_review_interval`:
  - run-up, review_count 1/2/3/5 → 2/4/6/6.
  - graduate: an interval that would exceed the deadline falls back to normal (not pinned
    to the deadline day).
  - `success=False` → 1 (even at/after deadline — no 0/negative).
  - `today >= deadline` → normal `[1,3,7,14,30]` by review_count.

`tests/tools/` (async, temp DB):
- `record_review` with an interview date set uses the window cadence + graduate rule.
- `record_review` with **no** interview date → normal cadence (regression guard).

`tests/` (temp DB) for the script's apply path: a small fixture DB → run reschedule →
assert each completion's `next_review_in` matches the planned first-pass day and
`review_count == 0`.

Existing suite stays green (`pytest`).

---

## 8. Risks / mitigations
- **Data safety:** timestamped DB backup before writes; `--dry-run` default;
  `review_count` reset / `last_reviewed` overwrite are safe (history preserved in
  `practice_events`). No schema change, no row deletes (repo rules).
- **v1 bugs fixed:** deadline pileup (now graduate-not-clamp); failed-review 0/negative
  interval (now always `1`).
- **Cosmetic:** dashboard reads `review_count` from `quest_completions`, so every problem
  shows "0 reviews" after the reset — expected for a fresh interview-prep cycle.
- **Other users / unset interview date:** runtime cadence falls back to normal.
- **Run timing:** plan is relative to run date; run with app closed.

---

## 9. Phase 2 (future, out of scope here)
Capacity planner over **all** curriculum problems (solved + unsolved) that assigns
explicit per-day work to hit a daily target by the interview date, with a view so the
user sees exactly what each day holds. Likely needs a `review_plan`/`study_plan` table
(additive migration) and an agent/dashboard read path. Reuses
`dsa_coach/domain/review_scheduling.py` (the `distribute_*` primitives) built in Phase 1.
