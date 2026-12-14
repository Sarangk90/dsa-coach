# Ink & Iris implementation plan

**DSA Coach Studio · 13 December 2026 · Visual implementation in progress**

Baseline is `feat/dsa-mastery-studio` at `85b897b`. Product requirements come from `docs/PRODUCT_JOURNEYS.md`. The 19 Ink & Iris screens establish visual direction and examples of state. They use sample answers, durations, code and outcomes. Production values must come from the learner’s session.

**Revised after Gemini Neon review · 13 December 2026.** Release A is ready for implementation. Sections 3–5 describe the planned behavior and acceptance tests for later releases. Section 6 records the decisions to challenge in the next independent review. No implementation changes are included.

## What success looks like

A returning engineer can see the next useful action immediately, recall one problem before a meeting, and pick up the second later without losing work. The same plan follows them from Coach to Progress. A completed warm-up ends visibly. The learner can choose new material or leave. Blind practice preserves the opportunity to recognize a pattern independently.

Keep Coach and Progress as the two main destinations. Retain the current chat, Python editor, local runner, visual traces, curriculum selector, Matrix, session history, notes, theme toggle, streaming and keyboard shortcuts. Keep free-text steering available throughout. Keep the memory formula, grading weights, providers and runner architecture. PR 3 corrects eligibility and the interview target for future reviews. Preserve stored dates and history.

## Scope decision

| Release | Deliverable | Server impact |
|---|---|---|
| A · Visual system | Ink & Iris across the existing app, clearer metric labels, date states, setup and editor hierarchy | None. Use current responses and controls. |
| B · Daily practice | Accurate scheduling, one-question option, progress, resume and closure | Shared planner, source-aware briefing, evidence provenance, advisory review queue and durable retry protection |
| C · Learning and practice | Drill feedback, guided lessons, workbench feedback and saved takeaways | Reuse existing drill, takeaway, solution and test routes. Reuse attempt receipts for drills. Keep lessons conversational. |
| D · Interview | Blind selection, clock continuity, help tracking and evidence-based debrief | Persist mock lifecycle and validate the debrief. Enforce blind behavior in both API and agent paths. |

The UI refresh can be reviewed and released independently. B–D are product changes. Until their data is available, keep the existing supported interaction or hide the new affordance. Never display simulated progress or a fabricated assessment.

## 1. Design contract

Extend `frontend/src/styles/tokens.css` and the current Tailwind setup. Use the existing theme switch. Introduce separate roles for links, solid actions and selected backgrounds so dark mode never puts light text on a light accent.

| Role | Light | Dark |
|---|---|---|
| Canvas / surface | #F7F7FB / #FFFFFF | #16171F / #21222D |
| Primary / supporting text | #1F2039 / #63647A | #F4F3FE / #B8B8CE |
| Hairline / accent wash | #E4E3EF / #EEEDFF | #37394C / #303055 |
| Interactive text | #5147B5 | #BCB6FF |
| Solid action / hover / text | #5146B9 / #3D339D / #FFFFFF | #695ED5 / #6E63D9 / #FFFFFF |

- Prefer pinned Fontsource packages. Bundle licensed Newsreader medium in roman and italic, plus variable DM Sans, locally with license notices and system fallbacks. Retain IBM Plex Mono for code and aligned technical values. Verify offline first paint with fonts unavailable as well as loaded.
- Use Newsreader medium for the greeting and page titles. Reserve italic iris for a known first name. Hide generic profile placeholders. Use DM Sans for questions, editor chrome, labels and answers. Target 15–16px for conversation, 14px for rows, 13–14px for controls, 12px for metadata and 13–14px for code. Implement sizes in rem with a 1.15 heading line height and 1.5–1.6 for long text.
- Scale the welcome heading with available space. Start at 28px below 600px wide, 32px on tablets and short laptops, 36px at desktop widths from 1024px, 40px from 1440px and 42px only on roomy displays at least 1600×950. Cap at 32px when height is 800px or less, preserving 28px on phones. Keep other titles at 24–32px. Avoid oversized greetings in an active conversation.
- Check 1280×720, 1366×768, 1440×900 and 390×844 with a three-title plan and a long name. At default desktop zoom the greeting, start action and composer must fit together. Reduce whitespace first, then move secondary shortcuts into a menu. Allow natural scrolling for long content, zoom and the mobile keyboard. Never clip a title or cover a focused input.
- Keep the layered mark, a faint lavender wash on the fresh opening only and one solid iris action per decision. Use the same neutral surface for long conversations and code. Use a visible offset focus ring independent of hover. Against #21222D the dark primary and hover fills measure 3.13:1 and 3.34:1. White text measures 5.04:1 and 4.72:1 respectively. Verify on actual adjacent surfaces, including tinted panels, and use a 1px #9890EB edge on #303055 panels.
- Start with a 684px reading column, 870px overview and flexible editor split. Allow 20–24px between groups, 16px surface corners, 10px action corners and restrained shadows. Keep semantic green, amber and red paired with words or icons. Avoid tinting code or long chat transcripts.
- Use shared button, status, progress, answer-choice and session-summary primitives. Preserve real controls omitted in the mockups, particularly New, Blind, Code, Sessions, theme, filters and Matrix. Show only relevant actions in context. Put overflow actions in an accessible menu on small screens. Keep design-preview navigation out of the app.
- Check the top bar, session drawer, dialogs, toasts, onboarding, composer, Markdown, trace drawer, CodeMirror, runner feedback, Progress and Matrix in both themes. Do not copy prototype-only inline styling into each component.

## 2. Journey specifications

### J1 · Open Coach and choose a next step — screens 1, 14, 15 and 17

**Frontend** — `App.tsx`, `components/TopBar.tsx`, `features/coach/CoachView.tsx` and a small opening component.

1. Show a stable loading skeleton until the session and briefing resolve. A failed request offers Retry and preserves typing. Avoid flashing a zero score or “Ready” while loading.
2. Resolve a session URL first. On a fresh chat, prioritize unfinished work, recent consolidation, a grouped rusty refresh, mixed recall, then a new lesson. New learners get a local recognition question or guided introduction. Setup status is independent of learning history.
3. Render the greeting, a compact list of titles and the start action together in the first Coach turn. Keep pattern names hidden. Provide “Just one question”, lesson, drill, mock and natural reply. Offer a time estimate only when a documented estimate is available. Use the question count otherwise.
4. Never show the old long opening plus the new card. Keep the agent’s first-turn context aligned with the visible plan, including a user who types “skip the second one”.

**Backend** — Pass the selected track into the briefing, return a structured resume target and use the shared plan in section 3. Preserve the existing opening text for older clients.

**Acceptance** — Fast Track, NeetCode 150 and All each show the same ordered titles as Progress. No history, no reviews, a long absence and an explicit session link each produce a usable first action. No extra LLM call on opening.

### J2 · Recall, pause, finish — screens 2–4 and 16

**Frontend** — Extract the review interaction from `App.tsx`, `CoachView.tsx` and `MessageTurn.tsx`. Use a single current item for free-text recall, existing inline Q&A and optional coding. Keep the workbench closed by default.

1. Show “2 of 3”, the prompt, one relevant past mistake as a question when available, and Save for later. Avoid revealing the answer before the attempt. A correct multiple-choice response alone does not establish an independently coded solve.
2. On submission show Saving, then a short takeaway, actual outcome and returned next review date. Separate incorrect, assisted and independent attempts. Never report a save based only on streamed prose. If persistence fails, retain the answer and offer safe retry.
3. Keep Next in the same session. A compact “2 of 3” is informational. The learner can skip, reorder, pause, leave the queue or ask for a new topic in plain language. The Coach can tee up the next question in the same turn. Show Next only if no prompt arrived for that item. Dismissing feedback never ends a session.
4. At the last item show a compact summary, one forward-learning suggestion and Finish for today. A one-question choice ends after one. Do not silently refill the list. Preserve skip and explicit review-date overrides, including conversational requests.

**Backend** — Extend the shared recorder used by manual and agent paths. Match the completed question by canonical ID, even out of order. A detour does not consume another question’s slot. Save the outcome before advancing. Use the date rules in section 5B.

**Steering test** — Start three, skip the second, answer the third, ask for a lesson, then resume. The URL stays on the same thread during review. Skipped work stays ungraded. The summary distinguishes attempted, skipped and remaining. No conflict dialog for a deliberate pivot.

**Acceptance** — Answer one, reload, resume at two, retry a duplicated event, then finish. Exactly one outcome per attempted item, one summary, no leaked pattern and no additional review until requested.

### J3 · Recognize a pattern — screens 5–6

**Frontend** — Keep a single `features/progress/PatternDrillCard.tsx` for both entry points. Show the unlabeled prompt, constraints and choices. On selection, display the chosen approach, correct approach, discriminating signal and a practice action on a miss. End with missed distinctions and the option to stop. Preserve the question during parent rerenders.

**Backend** — Existing drill data includes choices, correct pattern and signal explanation. Reuse it. Add a stable attempt key for safe retries before enabling automatic retries. Specific explanations of why a distractor fails require curated content or a grounded response. Use the existing general explanation when unavailable.

**Acceptance** — Both entry points behave identically. Failed saves remain visible. A retry records recognition once. Keep “Practice blind” available with an unassisted workspace after a miss, but mark the prior exposure so an immediate retry cannot count as fresh recognition. Offer a guided alternative.

### J4 · Learn and transfer — screens 7 and 19

**Frontend** — Keep the lesson inside chat. Use inline insight, example and teach-back blocks when they help. Allow tangents without a stage tracker. Support a small worked example, an optional trace, a contrast question and a genuine learner response. Offer an editable takeaway and the next problem in the same pattern. Keep explanations visible after a trace closes.

**Backend** — Use existing conversation history, visualizations and takeaway routes. No persisted lesson stage, forced tool call per turn or parsing of generated headings. A saved note alone does not award mastery.

**Acceptance** — A binary-search lesson can pause at the boundary example, resume and lead to a related question. Confirmed takeaways appear in Patterns once. Unrelated chat never displays a lesson tracker.

### J5 · Code, debug and verify — screens 8–9 and 18

**Frontend** — Update `CodeDrawer.tsx`, `PythonCodeEditor.tsx`, `VisualTraceDrawer.tsx` and the parent handlers. Keep the statement and examples accessible, fold repeated guidance visually and prioritize editable code. Offer a resizable split on desktop and a reversible Chat / Code switch on mobile without losing draft state.

- Draft → Run tests. Failure → show input, expected, actual and Debug with Coach. Pick a small informative failing case where available. Passing → Review solution. Explanation verified → Record solve. Save confirmed → finish or continue.
- Keep errors distinct for failing tests, timeout, missing tests, execution failure and external file conflicts. Invalidate a passing state after edits, quest changes or external replacement. Respect autosave and ETag conflicts. Do not overwrite a saved solution when entering blind practice.

**Backend** — Existing solution, run and progress APIs cover the base UI. Scope any verification to the exact code revision and explicit evidence. If no trustworthy verification is available, display “Tests passed” and request review. Never imply invariant, complexity or independence was verified from a test run alone.

**Acceptance** — Run, edit, fail, debug, rerun, explain and save. Switching views retains edits. A stale success cannot authorize a recorded solve. A conflict offers recovery without silent data loss.

### J6 · Timed mock and debrief — screens 10–11

**Frontend** — Use the same workbench with a quiet elapsed clock, problem, editor, Run and Finish mock. Suppress hints, pattern reveal, DIVE scaffolding, solution review and debug shortcuts during strict mode. Explicitly requesting help offers an assisted transition. Confirm abandonment of an active mock. Present the debrief as clarification, reasoning, implementation and testing, each with evidence, one next practice and an overall assessment only when supported.

**Backend** — Select an eligible target from the active curriculum outside the visible warm-up where possible. Prefer unseen material. When exhausted, disclose that this is a repeat before starting. Preserve an explicitly requested target. Persist server start, time budget, finish and assistance status. Enforce the same restrictions in agent tools and solution responses. Keep elapsed time across reload, freeze it on finish, and allow debrief regeneration without recording a second attempt. Validate structured debrief fields and render plain feedback or “Insufficient evidence” on partial results. Add an idempotent POST /api/sessions/{id}/mock/finish. Freeze the end time once under the session lock before requesting a debrief. Reuse a completed result on retry. Retry a failed generation without repeating the attempt. Preserve the existing general session finish route for notes.

**Acceptance** — Refresh at minute 18 without resetting the clock. Previously saved code, titles, paths, prompts and traces do not disclose a hidden solution or pattern. A failed debrief can retry without changing the recorded duration or creating another result.

### J7 · Understand progress — screens 12–13 plus existing Matrix

**Frontend** — Update `ProgressView.tsx`, `UpNextTab.tsx`, `PatternsTab.tsx`, `MasteryBadge.tsx` and `MatrixTab.tsx`. Preserve the source picker, interview-date editing, problem launch confirmations, notes, rescheduling, calendar and mistake details.

- Show problems learned as coverage, estimated recall across the selected curriculum as a model estimate, and Fresh as a count among learned problems. Explain the denominator in plain language. Never represent recall as the probability of passing an interview.
- Keep Fresh / Fading / Rusty counts visible with labels. Put the recommended action before the seven-day outlook. Remove the misleading overflow claim. Only describe due items as due. Hide the countdown for an unset date, show “Interview today” on the day, and offer Update or Clear for past dates. Do not silently change the profile.
- In Patterns, show a supported interpretation before the four dimensions, compare normalized values across different maxima, and show “Not enough evidence” for sparse histories. Prefer “Pattern recognition” and “Independence unknown” over internal labels. Retain exact breakdowns on demand. Make Matrix details available by keyboard and touch.

**Backend** — Keep existing weights. Correct the source of recognition evidence as specified in section 5D. Align forecast and review data with section 3. Defer historical trends until comparable dated evidence exists. Do not invent missing values or change scoring weights.

**Acceptance** — A fixture with 91 of 93 learned, 60% estimated recall and 21 fresh, 27 fading, 43 rusty makes the two denominators clear. No expired date yields negative countdown text. A new account sees no fake trend or success rate.

### J8 · Setup, history and interruption — screens 14–17

**Frontend** — Update bootstrap handling, `SessionsDrawer.tsx`, `TopBar.tsx`, URL restoration and the composer. Use the existing AI availability message. Offer local drills and Progress without a configured provider. Explain setup without collecting secrets in chat. Replace generic “Ready” when chat is unavailable and distinguish runtime authentication failure from missing configuration.

Keep active session URLs, human titles, empty-session filtering, track preference and light/dark preference. Show the last confirmed step with Resume. Label Save for later, End session and New session distinctly. Preserve a draft or warn before leaving when a write fails.

**Backend** — Return a resumable session ID, mode, safe title and checkpoint. Existing sessions without checkpoints reopen as ordinary conversations. Do not fabricate a position or reset a mock to zero.

**Acceptance** — Open a copied URL, resume from history, reload an interrupted review and restart an unfinished coding session. No ghost history item, duplicate opening, lost answer or unintentional new thread.

## 3. Backend work and interface contracts

### Findings at the reviewed revision

| Current behavior | Consequence | Change |
|---|---|---|
| `agent/sdk_agent.py:get_daily_briefing` uses Fast Track and cap 3. `api/routes_dashboard.py` accepts a source. `services/dashboard_service.py` defaults to 4 and limits smart picks to 3. | Different tracks, counts and problem lists can appear on the same day. | Share selection, source, date and cap. Setting every cap to 3 alone would still leave different orderings. |
| `UpNextTab.tsx` displays the smart plan but starts its first item. `App.tsx` selects the next item from the due batch and opens a fresh thread. | The stated sequence can change after the first answer. | Start the ordered batch from either surface and advance the same session. |
| Briefing finds unfinished work by title. Session details already include metadata. | A matching title cannot reliably identify the exact thread or item. | Expose a safe resume target and store a versioned checkpoint in session metadata. |
| `routes_progress.py` supports review idempotency keys, but drill writes lack a matching guard. The streamed `rep_logged` payload holds one result per tool batch. | Reconnects and repeated submissions can misrepresent saved progress. | Persist a stable attempt identity and reconcile from committed state on reload. |
| `App.tsx` chooses a mock from the review plan first and assigns the current time on resume. | The candidate may know the target and lose elapsed time. | Choose a mock separately and persist its actual start. |

### Proposed additive contracts

1. **One recommendation.** Use one helper in `services/dashboard_service.py` for briefing, dashboard, badge and Today. Inputs are user, source, study date, history and cap. Return the reason, ordered safe titles, status and remaining count. Default to three at most. Keep due inventory distinct from recommended work. Deduplicate by canonical ID internally. Advertise neither a rigid plan revision nor a client-managed scheduler.
2. **Read-only briefing.** Extend `api/schemas.py`, `routes_chat.py`, `frontend/src/api/client.ts` and `types.ts` together. GET /briefing accepts the source and never writes session metadata, updates history order or creates profile data. Use a read-only profile lookup with an in-memory default in the dashboard, student context and briefing call chain. Test a new database and concurrent mode changes for zero writes. Send source and launch intent (one, full or free text) on the first locked POST. Reconstruct the trusted opening server-side and persist it once with the first turn. For references such as “the second one”, compare the displayed title order via session-scoped opaque references. For example, return a keyed digest of the session, study day, source and canonical ID, then compare the presented sequence against recomputed references. Never send a pattern-prefixed ID for this purpose. Refresh and clarify if the selection changed. Do not inject client-supplied prose as an assistant message. Preserve old clients’ default source and avoid duplicate openings when retrying.
3. **Advisory review queue.** Store the accepted suggestions and their statuses in session metadata. Resolve Next from the remaining questions in that session. Update focus through the existing mode transition and keep chat on the same thread. Store one, full, paused or finished intent as appropriate. Never reject a valid out-of-order answer. Preserve `rep_logged` for older clients and add an ordered list of committed results for turns with multiple writes. New clients consume one representation only. Reconcile from session state after reconnect.
4. **Mock state.** Add mock start, finish, budget, assistance and debrief fields to workflow/session metadata. Use UTC timestamps for elapsed time and a single local calendar convention for practice dates. Derive remaining time from persisted instants. Preserve an old mock’s timing as unknown when no reliable start exists. Expose only allowlisted public values, including in tool events, session history, cached transcripts and blind solution payloads.
5. **Storage.** Build one additive v10 migration from the reviewed schema v9 in `storage/db.py`, mirrored in fresh schema creation. Include the attempt receipts in §5C, nullable blind evidence in §5D and a nullable profile day marker in §5B. Keep queues and mock state in existing session metadata. No new planning tables. Back up before migration, test on disposable v9 and earlier fixtures, rerun safely and verify historical event counts, dates and notes. Do not infer missing historical evidence.
6. **Frontend state ownership.** Extract session streaming and draft handling into focused hooks as those paths change. Keep server truth in the existing query cache, keyed by track and session where applicable. Keep draft text, open drawer and focus local. Refresh affected summary, schedule, patterns and matrix after committed changes. Protect against late responses from a different session. Use shared launch handlers for chat shortcuts and Progress. Keep current CSRF protection, save conflicts and explicit new-session confirmation.

## 4. Delivery order and review gates

| PR | Scope | Dependencies and review gate |
|---|---|---|
| 1 | Capture deterministic baseline fixtures, local fonts, tokens, shared primitives and shell | Compare the Ink & Iris welcome, conversation, workbench and Progress in both themes before widening the change. No server diff. |
| 2 | Finish visual parity, date states, setup, typography, responsive controls and accurate labels using available values | After 1. Compare against 19 mockups. Only ship supported states. Keep Matrix, traces, dialogs and existing workflows usable. No server changes. |
| 3 | Shared daily planner, read-only briefing, retention correction, bounded forecast, track-scoped metrics, additive v10 and evidence recording | Test all three sources, date boundaries, upgrade and rollback before exposing corrected metrics. Keep client changes backward compatible. |
| 4 | Advisory reviews, same-session launch and resume, durable retry handling, conversational track sync and safe history | After 3. Prove steering, ordering, recovery, duplicate handling and blinded recording across manual and agent paths. |
| 5 | Drill accuracy, lesson feedback, notes, safe blank slate, code revision checks and mobile workbench | After 4. Verify all tracks, failed saves and external-edit conflicts. |
| 6 | Mock selection, strict assistance boundaries, persisted timing and debrief | After 4–5. Validate assistance, reload, incomplete interviews and repeat-target fallback. Run cross-journey sign-off. |

Include regression tests, accessibility checks and relevant README changes in every PR. Replace the stale Sprint/Deep Rep instructions when updating the opening. Each release can stop at its own gate. Keep new writes disabled until the associated schema and compatibility checks pass.

### Validation before rollout

- **Fixtures** — New account, missing key, invalid provider response, no reviews, one review, three reviews, long absence, interrupted question, stale plan, expired date, empty track, legacy completion, previously saved solution and half-finished mock. Use generated learners, isolated SQLite and temporary solution files. Keep personal history out of snapshots.
- **Frontend** — Extend `frontend/e2e/studio.spec.ts` and the deterministic responder in `scripts/e2e_server.py`. Verify keyboard navigation, visible focus, dialog focus return, live save feedback, reduced motion, color contrast and 200% zoom. Test 360, 768, 1280 and 1440px widths. Avoid page-level horizontal scrolling. Give wide code and Matrix their own accessible scrolling surfaces.
- **Backend** — Extend API review regression, service recorder, storage, agent and domain tests. Cover different track IDs, date boundaries, explicit snoozes, partial batches, restart after a committed write but before acknowledgement, two tabs submitting the same answer, multiple tool outcomes, and old responses without new fields.
- **End-to-end** — Run `make frontend-build`, `make test-e2e`, `pytest`, `mypy dsa_coach/` and `ruff check .` from the project environment. Review screenshots after fonts load in both themes. Use read-only lint checks to avoid unrelated fixes. An isolated scripted coach verifies interactions, not the quality of live teaching. Review representative lesson and debrief transcripts separately.
- **Release** — Deploy additive server contracts before clients depend on them. If a capability is absent, retain the current chat or review path. Roll back client changes independently, preserve committed practice, and leave additive stored fields readable by old sessions.

### Recommended defaults for implementation

Use the selected curriculum everywhere, three suggested questions at most, no automatic backlog refill, a running mock clock across reloads, and explicit help tracking. Keep a repeat mock available when fresh problems run out. These are proposed behavior choices. The selected visual direction does not require them. Defer new trend analytics, a placement test, a separate interview cheat sheet, and any replacement of the memory engine.

## 5. Implementation gates

### Baseline and evidence

Tested an isolated archive of the reviewed commit with a temporary database, mocked chat and no personal history. The targeted API, services, storage, domain and agent suites passed 129 tests, including the real localhost disconnect test. TypeScript and the Vite production build passed with the runner config loader. Three Chromium tests in `frontend/e2e/studio.spec.ts` passed. These checks cover existing behavior. They do not validate the proposed UI, a live model, all browser engines or migration of a personal database.

**Reproduction for PR 3.** Given one question with an event yesterday and a successful review today, a next interval of eight days and an empty due list, the existing smart planner returned that question. A second fixture with only yesterday’s event and a future date also returned it. In `_build_smart_review_plan`, today’s event does not mark the question seen before the older event is examined. The recent branch can select items outside the due list. Preserve both fixtures as regression tests.

### A. Visual migration and interaction parity — PRs 1–2

- Remove remote font links and preconnects in `frontend/index.html` after local assets are available. Check CSS specificity in Markdown, inline code, CodeMirror and Mermaid. Preserve syntax highlighting and readable diagram text after theme changes. Give chart and status marks text equivalents. Verify the canvas and selected text across themes and at 200% zoom.
- Use a logical keyboard order through the plan, alternatives and composer. Enter submits, Shift+Enter inserts a line break, and composition events must not submit text. Keep focus on validation failures, return focus when overlays close and announce saved or failed once. Do not read each streamed token aloud. Replace unconditional smooth scrolling in `CoachView` with follow-at-bottom, a jump-to-latest action and reduced-motion support. Test long titles, long code, narrow landscape and an open mobile keyboard.
- Update existing test expectations deliberately. `real_data_smoke.spec.ts` asserts “Fresh Today” and “Ever Learned”. `studio.spec.ts` expects New to leave an active mock immediately. Replace those assumptions with denominator checks and Cancel / Confirm abandonment tests. Keep the real-data smoke opt-in. Add synthetic equivalents for CI. Verify ConfirmDialog, toast stacking, note editing, Matrix mistake hover/focus, calendar snooze, Q&A, Predict Next, trace navigation and code completion. Keep both supported launch commands documented. Show the appropriate one for a source checkout or installed CLI. Make the setup message clear about which actions stay local.

### B. Daily plan rules and edge conditions — PRs 3–4

| Event | Expected result | Regression test |
|---|---|---|
| Latest attempt is today | Never reselect automatically, even with earlier activity in the last three days | Synthetic reproduction above, tied timestamps and quest aliases |
| Recent item has a future date | Respect the date. Default to due-only automatic picks until explicit snoozes can be distinguished from optional early practice. Allow user-requested early review. | Snooze +2d, explicit month, failed review with override and midnight rollover |
| One question, Skip today or Finish early | End automatic prompting for that study day. Preserve unresolved due dates and show an explicit option to resume or do more. | Reload, New, another tab and a changed track cannot refill the warm-up |
| Pause or network loss | Retain the same active plan and position. A saved result awaiting feedback reopens its takeaway or next prompt. | Interrupt before write, after commit and before stream completion |
| Large backlog | Cap recommended work. Keep real due dates separate from forecast placements. Show a bounded preview and a count for later work. | More than seven days of backlog must not be dumped into the last day as currently done in `get_upcoming_schedule`. With 40 overdue and three suggestions per day, seven days show at most 21, with 19 remaining when all slots fill. Return the actual unplaced count |
| Interview is 1–6 days away | After the warm-up recommend a mock or targeted recall by default. Allow explicit new learning. Do not raise the automatic cap. | Check 7, 6, 1, 0, negative and cleared dates. No expired urgency. |

Use the newest event per canonical question before ranking. Keep a single learner-day budget across plans. Use one nullable profile field `warmup_closed_date` for the last study date on which the learner completed or declined the warm-up. Set it transactionally on explicit finish, completion or Skip today. Pause leaves it unset. Reuse the active session queue across tabs. Recheck shared completions before suggesting more. A skipped item is not a failure. Never move its due date without a scheduling request. Use a server-returned local study date for grouping. Refresh on focus and day change. Never parse a date-only value as a UTC timestamp for a local calendar label.

**After closure.** Coach, the Progress focus section and the header share the same closed state, including after reload. Show “Warm-up complete” or “Reviews paused” when supported by the outcome, otherwise “Done for today”. Prioritize learning or a mock. Offer “More reviews (N due)” only if due items remain. Extra practice does not clear today's marker. A mid-batch pause keeps Resume available.

**Track and metric scopes.** The dropdown persists a browser source, while `tools/session_quest.py:set_curriculum_mode` writes a learning mode. Treat All as a combined view, never pass it to a two-mode tool. Explicit track choices should update the next recommendation and keep a pinned session intact. On successful set_curriculum_mode emit curriculum_mode in state_updated. Refresh the picker, briefing and related queries. Preserve shared history by canonical ID. The dashboard currently mixes filtered coverage with all-event weekly reps and recall rate. Filter weekly reps and cold recall to visible canonical IDs. Label truly global activity separately. Define seven days as today plus six previous local dates. Use only tracked outcomes for the recall denominator. Show no rate for an empty sample. Keep average stability, recent activity, cold recall and the interview date available in Overview details.

**Retention correction in PR 3.** `progress_recorder.py` currently compares today with the interview date minus the nine-day buffer in `constants.py`. For automatic successful reviews this tightens far in advance and relaxes during the final nine days. Follow PRODUCT_JOURNEYS.md for new automatic intervals. Use 90% when the interview is 1–14 calendar days away and 85% otherwise, including the day itself, expired and unset dates. Test unset, −1, 0, 1, 6, 7, 9, 10, 14, 15 and 180. An explicit date wins even on a missed review. Keep the existing automatic failed-review and first-solve rules. Do not rewrite prior dates, introduce a hard pre-interview cap or remove buffer logic used by other workflows. The 1–6 day content recommendation is independent. Show a memory change only with comparable before and after values.

### C. Attempt identity, recovery and data integrity — PRs 3–5

1. Reuse session, canonical question, turn and editor revision information. The server generates one attempt key when creating each queue item or standalone attempt, stores it in session metadata and provides it to the UI. The client echoes the key and session reference. The agent tool accepts injected session context and resolves the same key from the canonical question without involving the LLM. Bind the key to the original attempt, including after the queue advances. Verify agent-first and manual-first writes, delayed retries and two tabs with different request times. Generate a stable turn ID before sending. Reuse it to check the existing session turn-status route after disconnect. A turn ID alone does not prevent replay. Never replay a completed model turn just to recover its UI. Treat cancelled, failed, in-progress, unknown and committed outcomes separately. Restore unsent drafts on failure.
2. Store a small receipt keyed by user, operation and attempt. Keep the canonical target, normalized outcome fields and minimal saved response, excluding code and transcript text. Disable duplicate clicks while pending. Under the database transaction check for a matching receipt before changing progress. Identical replay returns the original result. Different content under the same key returns a typed conflict. Reuse the same key after reload and across tabs for an active queued attempt. Recheck its saved status before writing. A deliberate new attempt gets a fresh key. No queue-position lock, plan revision or general-purpose payload hashing.
3. Acquire the session lock once at the boundary. The chat stream already owns it. Never reacquire that non-reentrant lock inside an agent tool. Perform receipt, event, schedule and checkpoint writes inside one same-task DB transaction. Keep model and runner waits outside the transaction. Preserve unrelated metadata when merging workflow state and turn statuses. Test cancellation and rollback between every pair of writes. Session locks alone do not serialize two different chats.
4. Narrow `api/client.ts` conflict handling before introducing new 409 responses. Only a file conflict carrying an ETag opens the disk-merge UI. An attempt mismatch offers to reload the saved result. A changed suggestion or an explicit reorder is handled conversationally. Return optional new fields to old clients. Keep the blind briefing response separate from the full dashboard item.
5. Separate pause, end, debrief and note extraction. Today the finish endpoint distills notes. Persist finished state before distillation, retry failed extraction without reopening the practice or duplicating an edited note. Session resume must use the checkpoint even when older messages fall outside the 200-message response or the item was already solved. Test invalid session URLs, rapid switching, stale responses and multiple empty sessions. Never surface a stale previous-session opening.

### D. Accurate learning signals — PRs 3–5

- `MessageVisualizations.tsx` currently compares custom answers to an exact option string. Never record a semantically correct paraphrase as a miss solely from string mismatch. Use choice IDs for fixed choices. Send free text for evaluation and leave it unscored if ambiguous. Key answers by session, turn and card ID rather than question wording. Preserve selection after reload. Make incomplete streamed Q&A blocks safe to display without exposing answer keys. Do not submit a fallback twice.
- `App.tsx` currently fires the inline recognition write separately from chat and ignores failures. Reconcile delivery independently. A successful chat must not hide a failed score write. A retry must not resend the learner’s message. Stabilize drill loading across inline callback changes in both parents. Changing tracks while a drill is open should offer to finish or restart. Test an empty pool, fewer than five items, repeated questions and rapid double clicks.
- For automatic recognition, add one eligible fading-pattern prompt to internal student context. Allow a skip, avoid mocks and ongoing tasks, and keep manual drills. No client scheduler. Keep internal pattern names out of the learner-facing question. Load a drill only on deliberate launch or source change. Stabilize parent callbacks and ignore late results after unmount.
- For J4, retain analogy → contrast → invariant → teach-back → related problem. Record an evaluated teach-back as learning evidence using existing teaching history. Initialize or update memory only through supported assessed practice. Never synthesize a correct recognition event from opening a lesson. For J5, log a confirmed recurring misconception once after diagnosis, excluding runner failures and repeated identical test clicks. Feed it into the next review without revealing the solution.
- **Blind evidence in PR 3.** The current roadmap counts all assistance-tracked reviews toward recognition. Add the optional session field and send it from App.tsx on manual reviews in PR 3, alongside the backend change. Record nullable `was_blind` from authoritative session state on manual and agent writes. Attach a recognition-credit flag to the same event when a drill already owns that evidence. Unknown, guided and revealed reviews do not qualify for blind credit. Include eligible blind attempts in the denominator and only successful unassisted ones in the numerator. A recognition check already scored by a drill must not count again as a blind review for the same evidence. Keep the review outcome for scheduling. Test unknown history, non-blind no-hint success, assisted blind attempts, eligible success, incorrect answers and overlapping drill/review. Label historical estimates clearly. Do not present an inferred score as observed performance. Corrected aggregates may change without rewriting stored attempts.
- Replace the current “one learner turn or passed quest” eligibility shortcut. A kickoff, a skip, a request for help or a previous item cannot unlock independent recall. Bind evidence and assistance to the current attempt. Use the actual hints, reveals and debugging help on that attempt as a minimum for manual reporting. Do not infer “Cold Verified” from zero hints alone. A verbal explanation can satisfy recall under the existing rubric without claiming code passed. Keep the later mandatory cold-code mastery gate out of scope.

### E. Workbench, strict mock and privacy — PRs 5–6

- `CodeDrawer.tsx` keeps cold-slate edits in memory. Add a separate recoverable local draft keyed by session, canonical question and attempt. Never autosave it over the reference solution. Explain recovery and discard semantics. Test reload, reopening the same question in a different session, pending 650ms autosave, failed writes, multi-tab edits and external changes. A solution missing starter code must receive a safe stub or a different target, never fall back to the saved answer. Stale test responses must match attempt, question and editor revision before updating evidence. The audited revision has specs for 93 of 93 Fast Track and 0 of 80 additional NeetCode problems. Test a saved solution without a spec in blind review and mock, using a known unique string that must be absent from responses and UI. Provide a neutral Python stub. If a mock lacks a usable statement, select another eligible target. Use session storage for same-tab draft recovery, clear on explicit save, finish or discard, and warn if storage is unavailable. Do not promise recovery after tab closure.
- `routes_solutions.py` currently strips the pattern header but can return saved code. For strict mocks return only a safe statement, starter and current attempt draft, including conflict responses. Derive strict state from the session. Check the tool list, tool execution, code completion, filenames, prompts, thinking display, trace replay, accessible labels and history for spoilers. Do not rely on a hidden toolbar. Keep the learner’s own submitted text intact. Pass the session reference to solution and conflict handling. Compute restrictions from that session. Use a safe display title in the sessions drawer and redact raw pattern-prefixed identifiers in list, message and turn responses. Keep internal associations on the server.
- Route a typed mock request and the mock shortcut through the same lifecycle. `ai/skill_router.py` includes code review in simulation and `agent/workflows.py` allows hints, review and universal teaching tools. Apply a strict allowlist before assistance. Resolve the documented interviewer nudge explicitly. Clarification is free, a solution hint requires consent and marks the attempt assisted. Keep the running clock through navigation, use server instants to correct drift, show overtime at 45 minutes and allow finish. Do not restart a clock while retrying feedback.
- Align `ai/skills/mock_interview.md`, the finish request and UI on one rubric. Preserve the existing five signal levels, display readable labels and allow insufficient evidence. Keep four assessed dimensions and one primary follow-up. Store examples supporting each assessment. Update practice once only when the existing recorder has adequate evidence and an eligible question. A verdict alone cannot grant mastery. Test partial answers, abandonment, assisted runs and two finish clicks.
- Preserve local-first boundaries. Local Run and local drills must work without sending code to a provider. Indicate when Review Code or Debug shares the current snippet with the configured coach. Never include provider keys, raw solution text or personal session transcripts in fixtures, screenshots or logs added for this rollout.

### Release sign-off

For each PR, map its changed behavior to a named test or a recorded manual check. Run the old client against additive backend responses and the new client with missing optional fields. Smoke-test a migrated disposable database twice, compare historical event counts and verify rollback can reopen it. Require no duplicate writes, no lost editor draft, no verified label without evidence and no surprise pattern reveal before enabling the affected feature. A visual-only release may proceed independently while these behavioral gates remain open.

## 6. Independent review handoff

**Accepted from Gemini Neon.** Keep conversational steering, one advisory queue, simpler durable receipts, no lesson tracker, a read-only briefing, automatic recognition through context, a dedicated mock finish action and tests alongside each PR. Preserve the working local setup path. Verify the proposed v10 upgrade before behavioral rollout.

### Decisions to challenge

| Decision | Reason and test for the reviewer |
|---|---|
| Responsive heading, 28–42px | A universal 32px cap loses the selected editorial hierarchy on larger displays. Challenge this with the short-laptop, long-name and zoom cases in §1. |
| Dark primary #695ED5, hover #6E63D9 | The suggested #6358D4 gives 2.91:1 against #21222D. Its proposed hover #756AE0 gives 4.29:1 against white text. Check both edges and labels on actual rendered surfaces. |
| Keep durable replay checks | A serialized SQLite write can still be repeated sequentially after a lost acknowledgement. Test restart, duplicate tabs and replay with changed content. Keep one receipt mechanism with no ordering constraint. |
| Six PRs | Separate planner correctness from conversational persistence. Verify PR 3 independently of PR 4. Keep forecast and metric computation out of the frontend-only release. |
| Use a 1–14 day window, no automatic deadline clamp | The configured buffer is nine days. The product specifies a target change, without a rule to force every next date before an interview. Check day zero and explicit overrides separately. |
| Trusted first-turn context and profile marker | The current ChatTurnRequest has no opening field. The profile has no preferences column. Reconstruct server-side and add a single day marker. Test concurrent GET and PATCH, literal references to yesterday’s list, and an older client. |

Review the baseline at `85b897b` against these decisions. For each disagreement, cite the file, the learner-visible consequence and a smaller alternative or failing test. Distinguish an existing bug from a proposed change. Review only, with no edits or production data access.
