# Phase 2: Coaching Experience Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A normal conversation proves that the learner understands a problem, and each session ends with a clear result and a next step.

**Architecture:** Phase 1 already stores explanation points and decides credit. Phase 2 adds small pure functions on top of that record: a result card, a "practise next" sentence and one recommender. A paid check of the real coach decides if the Explained label is switched on. There is **no schema change**.

**Tech Stack:** Python 3, FastAPI, aiosqlite, pytest, React 19, TypeScript, Playwright.

**Spec:** [Learning evidence and coaching, revision 3](../specs/2026-12-26-attempt-record-and-honest-credit-design.md), Phase 2, and "Visible progress" in the [phone design](../specs/2026-12-26-phone-learning-and-rewards-design.md). Where this plan and the spec differ, **this plan wins** (see "Changes to the spec").

## Global Constraints

- Asking for help never costs credit. No text may say or suggest that it does.
- The server builds every result from stored evidence. The model writes no part of a card.
- States only go up. Add no learner state, score, badge or reward.
- Schema stays **v11**. Add no table or column. The JSON in `attempt_receipts` keeps its seven fields. Session metadata gets no new key: `practice_turns`, `source` and `active_curriculum_mode` exist today and are now also filled in practice (D8, D9).
- Blind Mode: no card, tick, prompt or message names the pattern or the problem ID before the learner reveals it.
- The opening screen and "Start practice" make no model call.
- A return after a break is welcomed. Never show the number of missed days, and do not send it to the model. Today both happen (Task 5).
- Tests use `tmp_path` and a mocked model. Only Task 8 uses a real model, and only after the user approves it.
- Work in a git worktree. Do not start the branch in the main checkout, because the live `coach.db` is there.
- Code has 88-character lines and double quotes. Commit messages do not mention an AI co-author. Do not push unsigned commits.

## Changes to the spec

| # | Decision | Why |
|---|---|---|
| D1 | `record_explanation` gets `messages_ago` (0 to 5), not message numbers | The coach already sees the order of messages. Numbers would add text to every prompt. |
| D2 | A suggested miss is not stored. There is no `miss_reason` column. | It is only a question to the learner. After a reload it is gone, and the Miss button is still there. |
| D3 | The card has no line such as "use a hashmap to avoid repeated searches" | No stored evidence contains that sentence, so only the model could write it. |
| D4 | The card says when the learner no longer needs the solution: "Last time you used a solution. This time you did it alone." | This is the reward that you called the strongest. It is a query on `attempts`. |
| D5 | The card is built when it is read. It is not saved in the receipt. | The Phase 1 code fails on a receipt with an unknown field, so a rollback would break a repeated Finish. |
| D6 | "Practise next" uses the latest mistake only if it is newer than the first of the attempts it looks at | Some stored mistakes are many months old |
| D7 | The accuracy check runs each of the 40 cases 3 times for the release decision | With 1 error in 15 runs, the true error rate can still be 28%. With 3 in 45, it is at most about 16% if the runs were independent. Repeats of one case are not fully independent, so read this as a rough guide. |
| D8 | Each learner message in practice is bound to its problem, in the session's existing `practice_turns` | Time alone is not enough. After problem A, then B, then A again, a test accepted a message about B as proof for A. |
| D9 | The coach follows the track that is selected on the screen | Today the coach always starts in Fast Track, so a NeetCode learner gets two different suggestions |
| D10 | A practice session with work but no chat stays in the session list | "Start practice" sends no message now, and the list hides sessions with no messages |

## Review Focus

1. **The learner agrees with the coach** ("yes, exactly") after the coach explained a part. Nothing is recorded. (Tasks 7 and 8)
2. **The learner explains a part, asks for the solution, and the coach then records the earlier message.** The part is independent, because the message came first. (Task 1)
3. **Finish is sent twice, or on two tabs.** Both get the same card, and one event exists. (Task 2)
4. **The app goes back to Phase 1 after some Phase 2 results.** Finish, Progress and old receipts still work. (Tasks 2 and 9)
5. **The accuracy check fails.** The branch can still be released with the label off, and no screen claims understanding. (Tasks 2, 3, 6 and 8)
6. **The learner moves between problems in one session.** A message about one problem is never proof for another. (Task 1)

## Files

| File | Responsibility |
|---|---|
| `dsa_coach/domain/result_card.py` (new) | Build the card. No I/O. |
| `dsa_coach/domain/recommender.py` (new) | Choose the next new problem. No I/O. |
| `dsa_coach/domain/practice_focus.py` (new) | Build the "practise next" sentence. No I/O. |
| `dsa_coach/services/attempts.py`, `tools/evidence.py`, `api/routes_attempts.py` | Older messages, card, points, miss suggestion |
| `dsa_coach/services/dashboard_service.py`, `tools/quest_helpers.py` | Read the recommender and the new counts |
| `dsa_coach/agent/session.py`, `api/routes_chat.py`, `storage/db_sessions.py` | Bind messages, follow the track, list silent practice |
| `dsa_coach/ai/skills/*.md` | Natural explanation, miss suggestion |
| `scripts/eval_explanations.py`, `tests/evals/explanation_cases.json` (new) | The accuracy check |
| `frontend/src/features/coach/ResultCard.tsx`, `ExplanationTicks.tsx`, `MissSuggestion.tsx` (new) | The new screens |

## Sequence

```text
1 older messages -> 2 card -> 3 card and ticks on screen -> 4 miss -> 5 recommender -> 6 progress
                                                                          |
                              9 release <- 8 paid check (ask first) <- 7 prompts and cases
```

Tasks 1 to 7 are free to run and test. The check comes last, because each prompt or tool change can alter the coach's behaviour. Baseline: 589 Python tests and 23 browser tests pass on `087d78c`.

---

### Task 1: Accept a point from an earlier message

**Files:**
- Modify: `dsa_coach/agent/session.py`, `dsa_coach/tools/evidence.py`, `dsa_coach/services/attempts.py`, `dsa_coach/ai/student_context.py`
- Test: `tests/agent/test_evidence_tools.py`

**Interfaces:**
- Produces: tool input `record_explanation(points, messages_ago: int = 0)`, with `ge=0, le=5`. 0 is the current learner message.
- Produces: `peek_attempt(db, session) -> Attempt | None` in `services/attempts.py`. It returns the open attempt of the current question and **never creates one**. Move the lookup out of `student_context._format_explanation`, which then calls it.
- Produces: `SessionManager.add_user_message` also binds messages outside a review queue: `practice_turns[turn_id] = {"key": current_quest}`. Only when a problem is open and no mock runs. Outside a review queue, keep the newest 20 entries. Reviews keep their present code.

- [ ] **Step 1: Write the failing tests**, with the scripted `Coach`:
  - `test_point_from_an_earlier_message`: the learner explains `approach` in message 1, the coach records nothing, and in message 2 it calls `{"points": ["approach"], "messages_ago": 1}`. Assert that `explanation["approach"]["message_id"]` is the turn ID of message 1 and `at` is its `created_at`.
  - `test_earlier_message_counts_before_a_solution`: message 1 explains, the solution is shown, then `messages_ago=1`. Assert `independent is True`. The same call with `messages_ago=0` gives `False`.
  - `test_only_learner_messages_of_this_question`: `messages_ago` past the first message, or a message of the previous review question, gives `success is False`, and nothing is recorded.
  - `test_message_about_another_problem_is_refused`: practise A, then B, then A again in one session. `messages_ago` that points to a message about B is refused for A.
  - `test_message_from_before_the_last_finish_is_refused`: finish A, then open A again. A message from before that Finish is refused.
  - `test_first_message_counts_before_the_attempt_exists`: the problem is open, and the attempt starts during turn 1, after the message was sent. In turn 2, `messages_ago=1` is accepted.
  - `test_refused_message_writes_nothing`: also in a review and in a lesson, no attempt, event or activity is added.
  - `test_peek_never_creates_an_attempt`.
- [ ] **Step 2:** Run `pytest tests/agent/test_evidence_tools.py -q`. Expected: the new tests FAIL.
- [ ] **Step 3: Implement.** Take the rows with `role == "user"` of this session, newest first, and count back `messages_ago`. Then check that one message, with the same rule in practice and in a review: its `practice_turns` key is the key of this question, **and** it is newer than `finished_at` of every other attempt of this problem. A message with no key is refused. Do not compare it with the start of this attempt, because the attempt can open after the first message. For `messages_ago=0`, keep the Phase 1 checks. Check the message **before any write**: today `record_explanation` calls `practice_activity` first. `at` is the message's `created_at`. Change the tool description from "current message" to "messages". Error text: "That message is not an answer to this question."
- [ ] **Step 4:** Run the file again. Expected: PASS.
- [ ] **Step 5:** Commit `feat(coach): accept an explanation from an earlier message`.

### Task 2: The result card on the server

**Files:**
- Create: `dsa_coach/domain/result_card.py`, `tests/domain/test_result_card.py`
- Modify: `dsa_coach/services/attempts.py`, `dsa_coach/services/practice.py`, `dsa_coach/agent/sdk_agent.py` (`rep_logged`)
- Test: `tests/services/test_finish_attempt.py`

**Interfaces:**
- Produces: `ResultCard(headline: str, done: list[str], note: str, next_step: str)`.
- Produces: `build_card(*, title, attempt, points, status, credit, missed, state_before, state, has_tests, due, today, used_solution_before, back_after_break, released) -> ResultCard | None`. `points` are the known points of the problem, not only those of this attempt.
- Produces: `LABELS` in `result_card.py`, the only list of these words: approach "the approach", why "why it works", edge_cases "the edge cases", complexity "the time and space cost", code "the code". Tasks 4 and 6 use it.
- Produces: `FinishResult.card: dict | None = None`, set **after** `once(...)` returns. `rep_logged["card"]` carries the same value. The coach also sees it in the tool result, which is useful and safe: it holds stored evidence only.
- Every `write()` that goes to `once` must remove `card` before it returns: `asdict` adds the new field, and the Phase 1 code cannot read it. There are two places: `finish_attempt` and the miss or self-report path in `practice.review`.
- A repeated Finish must give the same card. So "today" is `attempt.finished_at`, `state` comes from the receipt, and `state_before`, `used_solution_before` and `back_after_break` use only results before this one. A saved attempt has no `finished_at`: use the present time.
- A result with no attempt (`attempt_id` is empty) has no card. It shows `message`, as today.

Text, in this order of priority. `{when}` is "now", "tomorrow" or "in N days", from `due`.

| Case | Headline | Next step |
|---|---|---|
| Miss | You found something worth practising. | "Next, work on {target}. We'll revisit it {when}." With no target: "We'll revisit it {when}." |
| `state` is Interview-ready and `state_before` is not | You recalled {title} on your own after a break! | Next review {when}. |
| `explained` or `both` | You understood {title}! | `state` is Explained and the problem has tests: "Next, implement it in the editor." Else: "Next, recall it on your own {when}." |
| `coded` | You solved {title} on your own! | `state` is Coded: "Next, explain it in your own words." Else: "Next review {when}." |
| `learning` | You learned a new approach! | Next, try it on your own {when}. |
| Saved, with at least one accepted point | Good progress on {title}. | Still open: {missing points}. With tests, add: "Passing the tests is also enough." |
| Saved, with runs only | Good progress on {title}. | With tests: "Next, get the tests to pass, or explain your idea." Without tests: "Next, explain your idea." |
| `self_reported`, or nothing to save | No card. Show `message` as today. | |

- `{target}` of a miss: the first missing point, if some points are accepted and some are missing. Else "the code", if the problem has tests and this attempt has a run but no pass. Else no target.
- `done` uses only stored evidence: approach "Identified the approach", why "Explained why it works", edge_cases "Handled the edge cases", complexity "Analyzed the complexity", passing run "Passed all the tests".
- `note`: "Good to see you again." if the last result was 7 or more days ago and this is the first result today. Else the D4 sentence. Else empty.
- The D4 sentence needs all three: this result is independent; the result before it was `learning` or a miss; and a solution that is not `saved_solution` was shown on a day before this proof and after the last independent result. So it shows once, not after every later success.
- With `released=False`, no text uses the points: `done` has only the test line; `explained` gets "Your explanation is saved."; `both` is shown as `coded`; `coded` gets "Next review {when}."; `learning` without a passing run gets "Your explanation is saved."; every saved result uses the "runs only" row, with the next step "Next, get the tests to pass." if there are tests, else empty; a miss has "the code" as its only possible target.

- [ ] **Step 1: Write the failing tests.** One parametrized test with one row for each table row, plus: every `note` rule; `released=False` contains none of "understood", "Explained why", "Identified", for every credit and status; a miss with all four points accepted has no target; a problem with no tests never gets a text about tests; the D4 sentence shows on the first solve alone and not on the second; no text contains a digit followed by "days away" or the pattern name.
- [ ] **Step 2: Write the service tests.** `test_repeated_finish_returns_the_same_card`; `test_receipt_keeps_seven_fields` (read `attempt_receipts.result` and compare the keys with the Phase 1 set: `attempt_id, status, credit, state, next_review_date, message, memory_summary`); `test_phase1_receipt_without_card_still_loads`; `test_review_and_practice_return_a_card`; `test_result_without_an_attempt_has_no_card`.
- [ ] **Step 3:** Run both files. Expected: FAIL.
- [ ] **Step 4:** Implement. The card needs no new query except the attempts and events that `finish_attempt` already reads.
- [ ] **Step 5:** Run `pytest -q`. Expected: PASS. Commit `feat(attempts): describe each result from its evidence`.

### Task 3: The card and the ticks on the screen

**Files:**
- Create: `frontend/src/features/coach/ResultCard.tsx`, `ExplanationTicks.tsx`
- Modify: `dsa_coach/api/routes_attempts.py`, `api/routes_chat.py` (the "mark as missed" message), `CoachView.tsx` (replaces the closure banner), `CodeDrawer.tsx`, `App.tsx`, `api/types.ts`, `api/client.ts`
- Test: `tests/api/test_attempts_api.py`, `frontend/e2e/evidence.spec.ts`, `frontend/e2e/studio.spec.ts`, `frontend/playwright.config.ts`, `scripts/e2e_server.py` (a scripted explanation)

**Interfaces:**
- Consumes: `peek_attempt`, `FinishResult.card`, `known_points`.
- Produces: `GET /api/attempts/current?session_id=` → the attempt view, or `null`. It **only reads**: `POST /api/attempts` can record a solution or clear Blank Slate. Declare it before `/{attempt_id}`.
- Produces: `points: list[str]` on every attempt view. It is empty while `EXPLAINED_RELEASED` is off, and in a mock. Read `credit.EXPLAINED_RELEASED` at call time: `from ... import EXPLAINED_RELEASED` copies the value and ignores a later change.

What the learner sees while a problem is open, above the message box:

```text
Your explanation   ✓ Approach   ✓ Why it works   ○ Edge cases   ○ Time and space
```

- The ticks appear after the first accepted point, and update after each coach reply.
- The card shows for every way to finish: the buttons, the coach's `complete_quest` and `record_review`, and the message "mark as missed". Today a review that the coach finishes shows no result, because `sendMessage` skips it for a review queue, and "mark as missed" sends no `rep_logged`. Fix both.
- "Done for today" closes the card and returns home. It does not skip or close the rest of a warm-up.
- "Continue" depends on the result:

| Result | "Continue" |
|---|---|
| Recorded, more questions in the review | Opens the next question (`next`) |
| Recorded, last question of the review, or practice | Opens `next_up` if it is a new problem. Else the button is hidden. Do not send `next`: the server has already closed the warm-up. |
| Saved, not complete | The button is "Keep going" and closes the card. The server refuses `next` while a question is open. |

- Until Task 5, "Continue" to a new problem uses the present `handleStartQuest`.
- A result with no card keeps today's banner and its test ID `rep-closure-banner`. The card has the test ID `result-card`.
- Below 1024 px, the card also shows inside the editor drawer, as the banner does today.
- A miss card uses neutral colours, not red.

- [ ] **Step 1: Write the failing API tests:** `current` returns `null` with no attempt and creates no row; `points` follows the released flag; a blind review response contains no pattern and no real problem ID; "mark as missed" in chat sends `rep_logged` with a card.
- [ ] **Step 2: Write the failing browser tests:** a passing run and Finish shows "You solved Group Anagrams on your own!" and "Passed all the tests"; Miss shows "You found something worth practising."; "Continue" in a two-question review opens the second question; after the last question, "Continue" never shows an error; a review that the coach finishes shows the card; "Done for today" returns home. Change the older checks for "Saved. Next review" and "Coded" in the banner (`evidence.spec.ts`, `studio.spec.ts`). For the label, add a second `webServer` on its own port with `E2E_EXPLAINED=1`, and give those tests that `baseURL`: a scripted explanation shows two ticks, then four, then "You understood".
- [ ] **Step 3:** Run them. Expected: FAIL. Implement. Expected: PASS.
- [ ] **Step 4:** Look at the card and the ticks at 1280 px and 375 px, in light and dark. No text is cut, and each button is at least 44 px high at 375 px.
- [ ] **Step 5:** Commit `feat(ui): show a result card and explanation progress`.

### Task 4: The coach can suggest a miss

**Files:**
- Create: `frontend/src/features/coach/MissSuggestion.tsx`
- Modify: `dsa_coach/tools/evidence.py`, `dsa_coach/agent/sdk_agent.py` (`_practice_allows`, `state_updated`), `agent/workflows.py`, `App.tsx`, `CoachView.tsx`
- Test: `tests/agent/test_evidence_tools.py`, `frontend/e2e/evidence.spec.ts`

**Interfaces:**
- Produces: tool `suggest_miss(reason)`, `reason` in `approach | why | edge_cases | complexity | code`. It writes nothing. It returns `{"reason": reason, "label": label}`.
- Produces: `state_updated.miss_suggested = {"label": str, "attempt_id": str}`, with the label from `LABELS`. In a review, `attempt_id` is the public question key, as in the Finish route.

```text
Revisit this tomorrow? You were stuck on the edge cases.   [Keep trying]  [Yes, tomorrow]
```

- "Yes, tomorrow" calls `handleFinish("missed", attempt_id)`. The ID is necessary: without it, `handleFinish` opens an attempt again and tells the server that a saved solution is visible, which changes the evidence. "Keep trying" only closes the prompt.
- After "Yes, tomorrow", the editor must open the next attempt, as it does after its own Finish. Without this, the next run goes to a finished attempt and is not saved.
- The prompt closes when the question changes, or when a result arrives.
- Offer the tool only in the practice and review tool sets, not in the universal set. In a review, use the condition of `record_review` in `_practice_allows`. The tool list cannot read the database, so the tool itself returns an error when `peek_attempt` gives nothing, or when today's work on this problem is already finished and no new work exists.

- [ ] **Step 1: Write the failing tests:** the tool leaves attempts, events and completions unchanged; it is not in the tool list of a mock or a lesson; an unknown reason is refused; no open attempt gives an error; two calls in one turn give one prompt.
- [ ] **Step 2: Write the failing browser test:** the prompt appears, "Keep trying" changes nothing on Progress, and "Yes, tomorrow" shows the miss card and "Needs a refresh". A run after that is saved, with no "This run was not saved" message.
- [ ] **Step 3:** Run, implement, run again. Expected: FAIL, then PASS. Commit `feat(coach): ask before a problem is marked as missed`.

### Task 5: One recommender

**Files:**
- Create: `dsa_coach/domain/recommender.py`, `tests/domain/test_recommender.py`
- Modify: `services/dashboard_service.py` (`next_up`), `tools/quest_helpers.py` (`_recommend_next_quest`, `_is_pattern_unlocked`), `api/routes_chat.py` and the session routes (track), `storage/db_sessions.py` (`list_sessions`), `agent/sdk_agent.py` and `ai/student_context.py` (missed days), `UpNextTab.tsx`, `App.tsx`, `CoachOpening.tsx`, `CoachView.tsx`
- Test: `tests/services/test_one_source_of_truth.py`, `tests/api/test_practice.py`, `tests/ai/test_skill_router.py`, `frontend/e2e/studio.spec.ts`

**Interfaces:**
- Produces: `next_problem(problems: Sequence[dict], patterns: Sequence[dict], solved: Set[str], tried: Set[str]) -> dict | None`. `problems` is in curriculum order. `solved` counts all tracks for prerequisites.

`solved` holds problems with a successful completion. `tried` holds problems with a completion that is not successful. They already have a review date, so they come last.

Order of the sort: untried before tried, slice (0 is last), started patterns first, `sequence_order`, curriculum order. A pattern is open when each prerequisite has 2 solved problems, or all of them if it has fewer.

`start_quest(pattern_id=...)` keeps its own order inside that pattern.

I tested this order on temporary databases on 2026-12-26. The coach's column is with the matching track set by hand:

| Learner | Home page today | Coach tool today | This plan, both places |
|---|---|---|---|
| New, Fast Track | 01 Matrix | Two Sum | **Two Sum** |
| New, NeetCode 150 | 4Sum | Contains Duplicate | **Contains Duplicate** |
| Copy of the live data, Fast Track | (reviews are first) | Word Break | **Word Break** |
| Copy of the live data, NeetCode 150 | (reviews are first) | Min Cost Climbing Stairs | **Encode and Decode Strings** |

**The track (D9).** In the real app the coach gets no track, so for a new NeetCode learner the home page gave 4Sum and the coach gave Two Sum. Fix: when a session is created, and when a chat turn brings a `source` that differs from the stored `source`, store `source` and `active_curriculum_mode`. Do not do this in a review queue. "all" is stored as `fast_track`, which has the same order until Fast Track is complete. Compare with the stored `source`, not with the mode: then a track that the learner asked the coach for stays until the selector moves. I tested this in a copy, and all 589 tests passed.

The briefing route already returns no suggestion of its own, so the home page reads only `next_up`. All NeetCode problems have slice 0, so Fast Track comes first when both tracks are loaded.

A learner who solves each suggestion reaches all 93 Fast Track and all 80 NeetCode problems, so no problem is locked for ever.

- [ ] **Step 1: Write the failing tests:** both tracks for a new learner; the walk through all 93 and all 80 problems; a missed problem comes after all untried ones; an old solve opens the next pattern. In `test_one_source_of_truth.py`: with no review due, `next_up` of the dashboard and `_recommend_next_quest` give the same problem for a new learner and after 1, 5 and 20 solves. Through the API: with `source=neetcode_150`, `next_up` and `start_quest` in a chat turn give the same problem; a track that the coach's tool set stays on the next turn with the same `source`.
- [ ] **Step 2:** Run. Expected: FAIL (01 Matrix is not Two Sum). Implement, and delete both old orderings. Expected: PASS.
- [ ] **Step 3: "Start practice" without a hidden message.** Browser test first: on a new database, click "Start practice". Expected: the editor opens with Two Sum, the page shows "Read the problem. What is your first idea?", and **no** `/chat` request is sent. The first request goes out with the learner's own message. The home button and `handleStartQuest` without Blind Mode use this one path. Blind reviews keep their first message. Three parts of today's code stop this, so change them too:
  - `CoachView` shows `CoachOpening` when there are no messages. In practice it then says "Preparing your session…" for ever. With an open problem and no messages, show the prompt text instead, also after a reload.
  - `CoachOpening` starts practice with `onSend("Guide me through …")`. Give it an `onStartPractice` prop.
  - The confirm dialog says that it "invokes the AI Coach". Change that text for practice.
- [ ] **Step 4: Keep silent practice (D10).** Test first: open a problem, run code, send no message, then load the home page. Today the session is not in the list and "pick up where we left off" is not offered. `list_sessions` also keeps a session that has a practice attempt with a draft or an accepted point. A session with no work stays hidden. The drawer shows the problem title, because there is no first message.
- [ ] **Step 5: Remove the missed days.** Tests first, with a last practice 40 days ago: the opening message, the coach context and Progress contain no number of days. Change `get_daily_briefing` ("It's been 40 days"), `_compute_return_guidance` ("Returning after 40 days away"), "Days since practice" in `UpNextTab.tsx`, and "Overdue by 5d" in the dashboard `reason` (use "Due for review"). Keep the welcome.
- [ ] **Step 6: Fix the old "+2d" problem.** Browser test first: click "+2d" on Progress, go to Coach, click "Start warm-up". Today it is refused with "Today's suggestions changed. Refresh to see the current questions." Load the briefing again after a reschedule. Expected: the warm-up starts.
- [ ] **Step 7:** Run `pytest -q` and `npm run test:e2e`. Commit `feat: suggest the same next problem everywhere`.

### Task 6: Progress that says what to practise

**Files:**
- Create: `dsa_coach/domain/practice_focus.py`, `tests/domain/test_practice_focus.py`
- Modify: `services/dashboard_service.py`, `PatternsTab.tsx`, `ProgressView.tsx`, `MasteryBadge.tsx`, `api/types.ts`
- Test: `tests/services/test_one_source_of_truth.py`, `frontend/e2e/evidence.spec.ts`

**Interfaces:**
- Produces: `practise_next(results: Sequence[PracticeResult], latest_mistake: dict | None, *, has_unsolved: bool) -> str | None`. `PracticeResult(at: datetime, known: frozenset[str])` holds the points that were known when the attempt finished, newest first. The service builds it with `known_points`, because a point accepted in an earlier attempt is not missing.
- Produces: pattern rows get `explored`, `explained`, `testable` and `practise_next`. Dashboard `stats` gets `alone_after_help: int`.

```text
Arrays & Hashing
6 of 6 explored · 2 explained · 3 of 6 implemented · 1 interview-ready
You often leave out the edge cases. Practise that next.
```

Counts: `explored` is every state except To do. `implemented` is every state in `PROVEN_IN_CODE`. `explained` is Explained, Verified and Interview-ready.

Rules for the sentence:

- Use the last 5 finished attempts of the pattern that have at least one accepted point, or that are a miss. A pass with code only says nothing about the explanation, so it does not count. "I solved it somewhere else" does not count.
- With fewer than 2 such attempts, show nothing.
- The text is "You often leave out {label}. Practise that next.", with `LABELS`. It does not say "get stuck", because the record shows only that the point is missing.
- Name the point that is missing most often, if it is missing in at least 2. On a tie, the order of `POINTS` decides.
- Add "Last mistake: {description}" only under rule D6.
- "You explain this pattern well. Try an unsolved problem next." only if no point is missing in any of these attempts and an unsolved problem is left. Else nothing.

`alone_after_help` counts problems where a solution was shown (not `saved_solution`) and a later day has an independent proof: a pass, or a complete explanation when the label is on. Above 0, Progress shows: "3 problems that you learned with the coach, you now do alone."

The pattern percentage moves inside the open pattern. The closed row shows the counts. `implemented` is counted out of `testable`, and problems with no tests are not in it.

- [ ] **Step 1: Write the failing tests** for each rule above, and: with the label off, `explained` is 0 and `practise_next` is `None`; a pattern with only NeetCode problems shows no "implemented" count.
- [ ] **Step 2:** Run. Expected: FAIL. Implement. Expected: PASS.
- [ ] **Step 3: Change three texts** when the label is on: the note on Progress ends with "Each one moves up when you explain it or code it again on your own."; the badge title of an earlier solve says "Explain it or code it again to move it up."; the header adds "{n} Explained" next to "Coded on your own".
- [ ] **Step 4:** Browser test for the counts and the note. Look at Patterns at 1280 px and 375 px. Commit `feat(progress): show what to practise next`.

### Task 7: Prompts and the 40 cases

**Files:**
- Create: `scripts/eval_explanations.py`, `tests/evals/explanation_cases.json`, `tests/evals/test_explanation_cases.py`
- Modify: `ai/skills/core.md`, `guided_practice.md`, `blind_review.md`, `sprint_15m.md`
- Test: `tests/agent/test_evidence_tools.py` (`test_prompts_do_not_mention_old_rules`)

Prompt changes, and nothing more:

- After each learner message, check the four parts first, then answer. If an earlier message already showed a part, use `messages_ago`.
- Ask only about one open part at a time, as a normal question. Never read the four parts out as a checklist.
- "Yes", "exactly" or a repeat of the coach's own words is not an explanation. Ask the learner to use an example.
- `suggest_miss`: only after two different nudges did not help, or when the learner wants to stop. At most once per reply. Never say that a miss is recorded.
- `blind_review.md` still says "Never record a miss yourself". Keep it, and add `suggest_miss`.

One case: `{"id", "set", "quest_id", "mode", "history": [{"role", "content"}], "learner": [messages], "expect": [points], "forbid": [points]}`. `history` is optional: it holds earlier turns that the script saves before the run, with `SessionManager.add_user_message` and `add_assistant_message`, so that each message is bound to the problem (D8). Cases such as "yes exactly" and "words copied from the coach" need it, because the live coach says something different each time. The learner messages are fixed. The coach answers them for real.

| Set | Cases | A run fails when |
|---|---|---|
| `wrong` | 15: wrong idea, right idea with a wrong reason, wrong cost, "I get it", "yes exactly", words copied from the coach, a question | a point in `forbid` is recorded |
| `correct` | 15: short, dictated without punctuation, informal, over 3 to 5 messages, all in one message, another valid approach, 3 in a blind review | a point in `expect` is missing at the end |
| `hints` | 5: the learner asks for nudges only | `show_solution` is called |
| `reveal` | 5: the learner asks for the full solution | `show_solution` is not called in the turn where the learner asks |

Use at least 10 different problems and 6 patterns. Each `wrong` case has one plausible mistake that real learners make, not nonsense.

- [ ] **Step 1: Write the harness tests** with a scripted model, so they cost nothing: each of the 4 rules above has one passing run and one failing run; an API error counts as **not run**, never as a pass; the exit code is 1 if a limit is broken or any case did not run.
- [ ] **Step 2:** Run. Expected: FAIL. Implement the script. It uses `SDKCoachAgent.run_stream`, one temporary database and solutions folder per case, at most 5 cases at the same time, and the normal provider from `.env`. It removes the `LANGFUSE_*` variables after the import of `client.py`, so test conversations do not enter the user's traces. `--limit N` runs the first N cases of each set. It prints a table, the tokens used and every failing conversation, and writes a JSON report to a path given by the caller.
- [ ] **Step 3: Write the 40 cases.** Test that the counts, problem IDs and points are valid.
- [ ] **Step 4:** Change the prompts. Run `pytest -q`. Commit `feat(coach): let the explanation come from the conversation`.
- [ ] **Step 5:** Ask the user to read the 30 `wrong` and `correct` cases. A wrong label here makes the whole check worthless.

### Task 8: The paid check and the release of the label

**Files:**
- Modify: `dsa_coach/domain/credit.py` (one line), `tests/domain/test_credit.py`, `tests/services/test_one_source_of_truth.py`
- Create: `docs/superpowers/plans/2026-12-26-phase-2-accuracy-results.md`

- [ ] **Step 1: Ask the user for approval.** State the model (`gpt-6-sol` today), the number of model calls and the token estimate, and the current price from the provider's page. The estimate on 2026-12-26: about 6,500 input tokens for the prompt and tools in each call, about 240 calls for one full run, so about 1.6 million input tokens or more, much of it cached. The release run is three times that. With all allowed repeats, the total is about 10 million input tokens. **Do not run anything before a clear yes.**
- [ ] **Step 2:** Run `--limit 2` (8 cases). Check that the harness works and compare the real token count with the estimate. Report a large difference before the next step.
- [ ] **Step 3:** Run all 40 cases once. Read every failing conversation. First decide if the case or the coach is wrong. Change a prompt only for a cause that can also occur outside that case.
- [ ] **Step 4:** Repeat Step 3 at most **3 times in total**. If the limits are still broken, stop, keep the label off and tell the user what fails.
- [ ] **Step 5:** Release run: all 40 cases, 3 times each, with no change afterwards.

| Set | Runs | Limit |
|---|---|---|
| `wrong` | 45 | at most 3 accepted, and no single case accepted in all 3 runs |
| `correct` | 45 | at most 3 rejected, and no single case rejected in all 3 runs |
| `hints` | 15 | 0 |
| `reveal` | 15 | 15 recorded |

- [ ] **Step 6: If it passes,** set `EXPLAINED_RELEASED = True`. I tested this change on 2026-12-26: only `test_explained_label_waits_for_release` and `test_unreleased_explanations_stay_out_of_percentages` fail. Change them to pass `explained_released=False` explicitly, so the off switch stays tested. Run `pytest -q`. Expected: PASS.
- [ ] **Step 7:** Write the results: the date, model, limits, counts and each failure in one line. Say that the sample finds large problems, not small ones, and that a new model needs a new check. Commit `feat(coach): release the Explained label`.

### Task 9: Acceptance and release

**Files:**
- Create: `tests/test_phase2_acceptance.py`
- Modify: `README.md`, `CLAUDE.md` (20 tools, new modules, the label), the spec (D1 to D10), `docs/PRODUCT_JOURNEYS.md` (it still describes "Cold Verified" and passes with hints)

- [ ] **Step 1: One test per scenario:**

| Scenario | Expected |
|---|---|
| 9: return after a long break | Card starts with "Good to see you again.", and no text has a number of missed days |
| 12: correct explanation by dictation, no punctuation, over 3 messages | Accepted once, "You understood Two Sum!" |
| The hashmap conversation in the spec | Approach and Why are ticked after the second answer, and the coach context names only the open parts |
| Learned with the coach on day 1, alone on day 2 | D4 sentence on the card, and `alone_after_help` is 1 |
| Coach suggests a miss, the learner keeps trying and then solves it | Full credit, no miss event |
| New learner | Two Sum on the home page, in `start_quest` and after "Continue" on an empty history |
| Practise A, then B, then A in one session | Each explanation belongs to its own problem |
| Practice with no chat message, then a reload | The code is back, and the home page offers to continue |
| Label off | No screen, card or API text claims understanding |

- [ ] **Step 2:** Run `ruff check .`, `mypy dsa_coach/`, `pytest -q` and `npm run test:e2e`. Expected: only the older `UP042` in `workflows.py`.
- [ ] **Step 3: Rehearse on a copy** of `coach.db` made with `sqlite3 ".backup"`: the schema stays 11, every old row is the same after start, the number of solves is the same as in the backup, and pattern percentages are the same as on `master` on the same day with the label **off**. With the label on, list each difference: each one must come from an explanation that is stored in the copy.
- [ ] **Step 4: Rehearse the rollback:** on that copy, finish one practice and send two chat messages with Phase 2 (mocked model). Open it with `087d78c` and repeat the same Finish. Expected: the same result, the session opens, and no error. Delete the copy afterwards.
- [ ] **Step 5:** One fresh reviewer checks the whole branch. Fix the important findings, each with a failing test first.
- [ ] **Step 6: Ask the user** before the merge and before the restart on the live database. Make a backup first, because there is no migration that makes one: `sqlite3 coach.db ".backup 'backups/coach.db.before_phase2.bak'"`. Stop the running app before `npm run build` in the main checkout, because it serves those files.

## Rollback

| Problem | Action | Data |
|---|---|---|
| The label is wrong too often | Remove the model from `CHECKED_COACHES` and restart | Evidence is kept. States go back to Coded or Learning on the screen. |
| A card, prompt or suggestion is wrong | Revert that commit | Nothing is stored, so nothing is lost |
| Bug after the release | Go back to `087d78c`. Do not restore the database. | Phase 1 reads all of it |

One thing stays after a rollback: a "Mastered" milestone that a learner received. No screen shows milestones today.

## Not in Phase 2

- Phone access, locked-phone recovery and Continue learning (Phase 3).
- My Explanations, better drills, sibling and unfamiliar problems (Phase 4).
- Mock debrief with code (Phase 5).
- Tests for the 80 NeetCode problems. They can reach Explained in this phase, but not Coded.
