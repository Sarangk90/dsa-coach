# Practice Matrix: Hover to Reveal Mistakes/Challenges

**Date:** 2026-07-06
**Status:** Approved design (pre-implementation)
**Context:** The Practice Matrix tab already draws a colored box (🟩 first solve, 🟦 review
pass, 🟧 review fail) on the day a problem was solved or reviewed. The agent already
records *why* a review went a certain way — mistakes (`mistakes` table: type,
description, lesson learned, recurrence count), concept-level teaching notes
(`concept_understanding`, `teaching_history`), and the raw event facts (`practice_events`
table: success, hints used, time spent) — but none of it is visible on the dashboard
today. The user wants to hover and immediately see what happened, without invoking the
agent, at two levels: a specific problem's event boxes, and a pattern's header (for the
broader concept-level learning that doesn't belong to a single problem).

---

## 1. Goal

Two hover surfaces, both read-only, both additive to the existing matrix:

1. **Event-cell hover** (any colored box in a problem's row): that day's exact facts from
   `practice_events` (event type, pass/fail, hints used, time spent) plus any mistakes
   logged for that problem (`mistakes` table, matched by `quest_id`): type, description,
   lesson learned, recurrence count.
2. **Pattern-header hover** (the "▼ Pattern Name ██░░ done/total" bar): pattern-wide
   mistakes, struggling concepts, and concept-level learning notes — data that is
   inherently pattern-scoped and doesn't belong to any single problem row.

## 2. Non-goals

- **No day-level precision on mistakes.** `mistakes` rows are keyed by
  `(user_id, pattern_id, mistake_type)` — a recurrence bumps a counter on the *original*
  row rather than creating a dated record of each occurrence. So a problem's mistake list
  is the same regardless of which of its event boxes you hover; the tooltip does not claim
  to know which specific date a mistake happened on.
- **No problem-level precision on the recurrence count either — this is stronger than it
  sounds.** `add_mistake`'s dedup key is `(user_id, pattern_id, mistake_type)`, **not**
  `quest_id`. The stored `quest_id` on a mistake row is whichever quest was active the
  *first* time that mistake type was logged for the pattern; if the same mistake type
  recurs later on a *different* problem in the same pattern, the counter still increments
  but `quest_id` is never updated to reflect it. Verified against real data: this cannot be
  disproven or confirmed from `mistakes` alone (no per-occurrence history is kept), so it
  must be treated as a live possibility. Consequence, accepted as-is (not fixable from the
  dashboard): a problem's hover may **overstate** how many times that specific problem
  tripped you up, and a *different* problem in the same pattern that genuinely triggered
  the same mistake type may show **nothing**. To avoid implying false precision, the
  tooltip labels the count explicitly as pattern-scoped (e.g. "flagged 3x in this
  pattern"), never as "on this problem."
- **Generic over event type — no hardcoded glyph list.** The hover applies to whatever is
  in a row's `cells` dict, whatever type it is (first solve, review pass, review fail, or
  any future type). Nothing here special-cases `"first"` vs `"review_pass"` vs
  `"review_fail"`; if the set of event types changes on the tracking side later, hover
  support follows automatically.
- **No fuzzy-deduplication of near-duplicate concept strings.** Checked against real data:
  `concept_understanding` already has near-duplicate concept names for the same real-world
  idea (e.g. for pattern `trees`: *"In-place tree transformation"*, *"In-place tree
  transformation invariant: swap current node children..."*, and *"Tree transformation
  with in-place modification: invert subtree contract..."* are three separate rows for
  what's conceptually one topic — a consequence of `record_learning` keying on exact
  string match, not something this feature can or should fix). The pattern-hover's concept
  notes section shows rows as they exist, most-recent-first, capped (§5) — it does not
  attempt to merge or clean these up.
- No editing of mistakes/events/concepts from the dashboard (stays read-only).
- No schema change, no migration, no agent/tool changes, no `quests.json` changes.
- No new dependencies, no JavaScript — pure CSS `:hover`/`:focus`, same
  `st.markdown(unsafe_allow_html=True)` mechanism the matrix already uses.
- Command Center and Pattern Notes tabs are untouched.

## 3. Event-cell hover — data layer (`dsa_coach/web/data.py`, additive only)

`get_practice_matrix()` keeps its existing `cells: {date: marker}` shape byte-for-byte
(current tests keep passing unmodified) and gains two new per-problem fields:

- **`cell_events: {date: {event_type, success, time_minutes, hints_used}}`** — the detail
  behind each marker. Today `practice_events` rows are read to build the marker string and
  then discarded; this keeps the small dict too, for the same rows already being read (no
  new query).
- **`mistakes: [{mistake_type, description, lesson_learned, recurrence_count}]`** — fetched
  via the existing `db.get_pattern_mistakes(user_id, pattern_id)` once per pattern (inside
  the existing per-pattern loop, not per problem), then matched to rows by `quest_id`.
  Problems with no mistakes get an empty list.

No schema change — every field read already exists on `practice_events` / `mistakes`.

## 4. Event-cell hover — rendering layer (`dsa_coach/web/dashboard.py`, additive only)

In `_problem_row_html`, each day cell that has an entry in `prob["cells"]` (regardless of
which marker) gets its glyph wrapped in a small hoverable trigger:

```html
<span class="dsa-tt">🟩<span class="dsa-tt-box">... content ...</span></span>
```

Tooltip content, built from `prob["cell_events"][d]` + `prob["mistakes"]`:
- Header line: short date + event type + pass/fail icon.
- Hints line — **always shown** (`hints_used` is `NOT NULL DEFAULT 0` in the schema, so
  `0` is a real, meaningful "clean run" signal, not a missing value).
- Time line — shown **only when `time_minutes` is not null** (most `review` events have
  it as `NULL` today; only some `solve` events record it).
- If `prob["mistakes"]` is non-empty: a divider, then each mistake as
  `[mistake_type] description`, an italic `lesson_learned` line when present, and
  `(flagged Nx in this pattern)` when `recurrence_count > 1` — worded as pattern-scoped,
  per §2, never implying the count is specific to this problem. No cap needed: a single
  `quest_id` can have at most one row per mistake type, and there are exactly 7 valid
  types (`VALID_MISTAKE_TYPES`), so the list is naturally bounded at 7.
- **All free-text fields (`description`, `lesson_learned`, `mistake_type`) are
  HTML-escaped (`html.escape()`) before interpolation.** Verified against real data that
  this is not theoretical: current mistake descriptions already contain literal `<`/`>`
  characters (e.g. `"r+i < rows or r+i >= 0"`, `"len(self.map) > self.capacity"`) which
  would otherwise be parsed as HTML tags inside the `unsafe_allow_html=True` block and
  corrupt the tooltip's rendering.

New CSS (added once, near the existing `_matrix_palette`-driven styles):
- `.dsa-tt { position: relative; cursor: help; }` and `.dsa-tt .dsa-tt-box { visibility:
  hidden; opacity: 0; ... }` revealed via `:hover`/`:focus`.
- **Anchored below the cell** (`top: 125%`), not above. Verified: the matrix's horizontal
  scroll wrapper sets `overflow-x: auto`, which per spec forces `overflow-y` to compute as
  `auto` too — so a tooltip popping *upward* from a row near the top of a pattern's table
  could get clipped against the scroll container's top edge. Anchoring downward avoids
  that for every row.
- Fixed dark-background/light-text style regardless of the dashboard's light/dark theme
  (standard tooltip convention) — avoids extending `_PALETTE_LIGHT`/`_PALETTE_DARK` with
  more variants for something that should stay legible against arbitrary content behind
  it.

## 5. Pattern-header hover — data + rendering (additive only, same two files)

**Data (`get_practice_matrix`, per pattern, inside the existing pattern loop):**
- **`pat["mistakes"]`** — the *same* list already fetched via `get_pattern_mistakes` for
  the event-cell hover (§3), reused with zero extra queries. This also surfaces the 6
  mistakes with `quest_id = 'unknown'` (§8) that are otherwise invisible, since they're
  not attached to any problem row.
- **`pat["concept_notes"]`** — from `db.get_pattern_concepts(user_id, pattern_id)`
  (existing method, one call per pattern), filtered to entries with non-empty `notes`,
  each as `{concept, notes, understood}`. **Sorted by most recent `taught_at` (falling back
  to `diagnosed_at`) and capped at 6.** The cap is necessary, not cosmetic: checked against
  real data, pattern `trees` alone has **21** such rows today (see the near-duplicate
  concept-naming issue in §2) — showing all of them would produce an unreadably long
  tooltip. Most-recent-first is also the most useful ordering for pre-interview review.
- **`pat["struggling_concepts"]`** — from `db.get_struggling_concepts(user_id)`, called
  **once for the whole matrix build** (not per pattern — it already returns every
  pattern's data in one query) and grouped by `pattern_id` client-side. Checked against
  real data: only 4 rows exist today across all patterns, so no cap is needed.

No schema change — `get_pattern_concepts`, `get_struggling_concepts`, and
`get_pattern_mistakes` all already exist and are read-only.

**Rendering (`_pattern_summary_html`):** per the earlier decision, the **entire header bar**
becomes the hover trigger (same bar already used to collapse/expand the `<details>` block
— hover and click are independent events, so this doesn't interfere with the existing
collapse/expand behavior). Tooltip sections, each omitted when empty:
1. Mistakes (identical formatting to §4's mistakes section — `[type] description` +
   italic lesson learned + `(flagged Nx in this pattern)`).
2. Struggling concepts — concept name + why (`not yet understood` / `explained N× with a
   confused/partial response`).
3. Concept notes — concept name + a ✅/⚠️ icon for `understood` + the note text, plus a
   trailing "+N more" when truncated by the cap above.

Same rules as §4 apply here: all free-text (`concept`, `notes`, mistake fields) is
HTML-escaped (checked: 4 of today's `concept_understanding.notes` values already contain
`<`/`>`/`&`), and the tooltip anchors below the bar for the same overflow-clipping reason.

## 6. Performance

Measured against the real `coach.db` (166 curriculum problems, 17 patterns, 303 practice
events, 25 mistakes, 89 concept notes):
- `get_dashboard_data()` today: **~17ms** end-to-end.
- Precise combo for both hover surfaces — `get_pattern_mistakes` + `get_pattern_concepts`
  once per pattern (17 patterns) plus `get_struggling_concepts` once total — measured at
  **~11.4ms** for all of it.
- The dominant existing cost is building ~166×~28 HTML table cells, which already happens
  today; this change only adds string content to cells/headers that already have data
  (sparse — most cells stay untouched).

Net: dashboard load goes from ~17ms to an estimated **~28ms**, still far below anything a
user would perceive, and dwarfed by Streamlit's own render overhead. A deterministic
call-count test (§7) enforces "once per pattern, not once per problem" directly, rather
than relying on a wall-clock budget that a real N+1 regression could still sneak under
(see §7 for why a timing threshold isn't tight enough to catch this).

## 7. Testing (TDD — written first)

- `tests/web/test_practice_matrix.py`:
  - `cell_events` populated correctly for a solve event with `hints_used`/`time_minutes`
    set, keyed by the same date as the existing `cells` marker.
  - `mistakes` list attached to the row with the matching `quest_id`; empty list for
    problems with none; a mistake logged against `pattern_id` X never leaks onto a
    different pattern's rows.
  - Existing tests/assertions on `cells` shape are untouched and still pass.
  - New: seed a temp DB with several patterns and several problems per pattern, patch/spy
    `SyncDatabase.get_pattern_mistakes`, and assert it is called **exactly once per
    distinct pattern** — not once per problem. This directly enforces the design intent
    (§3) and catches an N+1 regression deterministically; a wall-clock threshold would not
    (166 problems × ~0.3ms ≈ 50-80ms would still pass a loose ceiling like 200ms while
    silently reintroducing the exact regression this test exists to prevent), and timing
    assertions are flaky on a loaded CI box regardless.
  - New (pattern-level, §5): `pat["mistakes"]`/`pat["concept_notes"]`/
    `pat["struggling_concepts"]` populated and correctly grouped by `pattern_id`; the
    concept-notes cap-at-6 + most-recent-first ordering, using a seeded fixture with more
    than 6 noted concepts for one pattern (mirroring the real `trees` case); same
    call-count discipline extended — `get_pattern_concepts` once per pattern,
    `get_struggling_concepts` **exactly once total** (not once per pattern).
- `tests/web/test_dashboard.py` (or a new focused test): rendering a problem row with no
  mistakes produces no empty mistakes/divider markup; a row with a mistake includes its
  `mistake_type` and `description` in the output; a cell with no event gets no tooltip
  wrapper at all; a pattern header with no concept notes/struggling concepts/mistakes
  renders with no empty tooltip sections.
  - **Regression test for the HTML-injection bug found during design review:** render a
    mistake whose `description` contains literal `<`/`>`/`&` characters (real example from
    `coach.db`: `"r+i < rows or r+i >= 0"`) and, separately, a concept note with the same
    issue (real example: from the `concept_understanding` rows containing `<`/`>`/`&`);
    assert the output contains the escaped entities (`&lt;`, `&gt;`), not the raw
    characters — i.e. assert no unescaped `<` appears anywhere in the rendered tooltip
    HTML for either surface.

## 8. Known data-quality gaps (informational, not blocking)

Checked against the real `coach.db` while designing this — none are fixable from the
dashboard, all limit how much shows up at first or how clean it looks:
- **Every `practice_events` row today has `success = 1`** (0 failures ever recorded across
  303 events). The review-fail (🟧) glyph and the tooltip's ❌ icon are implemented
  correctly but won't be exercised by real data until something actually gets logged as
  failed — matches the user's own observation that they've never seen that indicator.
- **6 of 25 `mistakes` rows have `quest_id = 'unknown'`** — invisible on a problem row, but
  now at least surfaced via the pattern-header hover (§5), which doesn't require a
  `quest_id` match.
- **Near-duplicate concept names inflate the concept-notes section** (§2) — e.g. pattern
  `trees` has 21 noted rows that read as roughly 8-10 genuinely distinct concepts, phrased
  slightly differently each time. The cap + recency-sort (§5) keeps the tooltip readable
  but doesn't clean up the underlying duplication.

## 9. Rollout / risk

Fully additive — two files touched (`data.py`, `dashboard.py`), no schema/migration, no
agent/tool changes. Reversible by reverting those two files. Manual regression per project
convention: `pytest` green, `python coach.py dashboard` opens and the matrix still renders
(glyphs, colors, pattern collapse/expand) exactly as before, now with hover on event cells
and pattern headers.
