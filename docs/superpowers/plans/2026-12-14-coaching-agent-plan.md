# Coaching agent · From guided understanding to independent interviewing

14 December 2026 · Implementation plan for the local Studio · Proposed, no runtime changes

**Decision.** Keep one coach. Make the server responsible for what the coach can see, do and count. Let the model decide how to explain the next idea within those boundaries. Ship the smallest end-to-end test of that approach first.

**The outcome to optimize** is solving a previously unpracticed, unlabeled problem under time pressure, explaining the reasoning and testing the code without help. Delayed recall of a familiar problem is useful supporting evidence. A good explanation today is a reason to try again independently.

**Next pull request.** Fix the three reproducible review transitions in section 1 below. In parallel, start the [personal interview pilot](2026-12-14-interview-practice-pilot.md) in isolated sessions. Get a baseline before teaching changes. If the interview is close, prioritize an actual timed attempt and its debrief over further prompt design. No interview date is assumed.

Existing commitments from [Product journeys](../../PRODUCT_JOURNEYS.md), [Ink & Iris](2026-12-13-ink-and-iris-studio.md), [review to relearning](2026-12-14-review-to-relearning.md) and [teaching experience](../specs/2026-12-14-teaching-experience-design.md) remain. This plan refines the order after teaching Phase 1. Keep conversational controls, the quiet review strip, tab-local drafts, protected saved solutions, one next action, explicit rescheduling and the zero-model-call opening.

### Reading guide

| Priority | Change | Evidence to proceed |
| --- | --- | --- |
| First | A1. Isolate the review and reject stale credit | Three reproduced failures become passing API tests |
| Next | A2 and B. Unify permissions, assistance, dates and progress | Honest receipts, no silent exposure, no readiness bump from snoozing |
| Interview value | C. Target the missing decision, then withdraw help. D. Practice under time and debrief | One full learning cycle, an unfamiliar timed attempt and a debrief grounded in submitted work |
| Product value | E. Repeat with a second profile, measure costs and test a separate installation | A new learner can complete the cycle without the founder's defaults or manual coaching |

## 1. What was checked

Reviewed the working checkout at `85b897b` plus local changes, including the new relearning skill. Ran offline checks on the real Python functions and FastAPI routes, with temporary SQLite, synthetic sessions and a stubbed provider stream. Observations describe the request assembled by the app and resulting records. They do not establish what a live model would say or how much a learner improved.

| Reproduced case | Observed behavior | Required regression |
| --- | --- | --- |
| **1. Blind A → “Teach me this again.”** | The next request contained both `relearning` and `BLIND MODE ACTIVE`. The explicit transition updates metadata after building the student context. | Exact chat command, button and mid-turn tool transition all switch prompt, allowed context, tools and reasoning together. No stale blind directive during the lesson. |
| **2. Teach A → skip → blind B** | A unique marker from the lesson was still in B's model messages. The UI's attempt visibility rules alone do not isolate the model. | Put different markers in A's answer, shared code, trace and tool result. None reaches any B request, including after resume. A's authorized history stays readable. |
| **3. Delayed Q&A result from A after B opens** | A first submission to `/api/drill/record` with A's old key returned 200 and set B's `recognized` flag. | Stale first submission changes neither item nor stats. Exact repeat of a committed receipt returns the saved result only. Conflicting retries fail. |
| Ordinary practice and blind review | “Why do we undo this choice?” loaded code review. “Can I use quicksort?” selected the 15-minute sprint. “I am not ready for a mock interview” selected mock instructions in greeting. | No grading rubric on a concept question. Algorithm words never set a time budget. Only a real mock launch creates an interview. |
| Interview on 1 December, study day 14 December | Advice said day before/of. | Expired date produces no countdown or cramming instructions. |
| Same-day nonblind tracked review, zero hints | A future interval of 1 day produced `cold_verified`. With identical evidence, 7 or 30 produced `interview_proof`. | Moving a due date cannot improve the record of demonstrated ability. |
| Real mock lifecycle, assist once, then another chat turn | The live mock had zero tools, correctly. Its hardcoded prompt bypassed the skill. Permission for a nudge remained in both requests. | Keep the zero-tool boundary. Only the authorized response can give a nudge. Later turns retain assisted status without renewed permission. |

The synthetic first blind request had 13,560 system-text characters and ten tools. The fixture used the three due questions from the practice API tests. The count excludes history and tool schemas. No live latency or token savings were measured. Capture the actual request and usage before optimizing.

## 2. Which parts of the original coach to recover

The original prompts are design sources. Compare the working Phase 1 baseline with the revised skills using the same current tools. To isolate the value of a legacy technique, switch only that instruction in a synthetic replay. Never reconnect an obsolete write protocol to a learner database.

| Source in Git | Recover | Adaptation |
| --- | --- | --- |
| `ca2601f:dsa_coach/ai/prompts.py` lines 87–106 and 177–207 | Identify whether recognition, the invariant or an edge case is missing. Increase help one step at a time. | Use the answer already given. Ask one distinguishing question only if it changes the next move. |
| `a8676ee:dsa_coach/ai/system_prompt.py` pillars 1–5 and 7 | Start from familiar work, isolate a helper, reveal structure, connect to code, test explanation. | Skip steps the learner can demonstrate. Prefer the actual changing state. Use an analogy only when it helps. Honor a direct request for code during teaching. |
| Same file, pillars 6, 8, 9, 12 | Adjust support locally, intervene at the recurring mistake and help a frustrated learner regain traction. | The five support tiers and interview bands already exist in [student_context.py](../../../dsa_coach/ai/student_context.py). Use the tier as initial guidance. Do not infer distress from typing speed, a long gap or a silence. |
| Same file, pillars 10, 11, 13 and readiness indicators | Specific feedback, invariant reasoning, clarifying assumptions, discussing cost, testing before Run and responding to a nudge. | Use natural language. Save the interview rubric for the debrief. Treat missing evidence as unknown. |
| `fe33ac7:dsa_coach/ai/system_prompt.py` and `f7cd6d9` modular split | Compact per-turn instructions and reusable skills. | Remove duplicate rules from core, runtime strings and supporting skills. No mandatory three-element example, canned encouragement, automatic mastery from teach-back or fixed percentage predicting a hire. |

**Revision to the earlier proposal.** Avoid a separate skill for every technique. Start with the [existing skill files](../../../dsa_coach/ai/skills) and extract shared material only when two journeys use the same behavior and a test shows why it needs one owner.

## 3. Decision model

Use a small, immutable per-request decision beside [skill_router.py](../../../dsa_coach/ai/skill_router.py). It is derived data. It does not add a persisted lesson stage, an agent network or another model call.

```text
Trusted session + active attempt + learner action + relevant evidence
        ↓
Apply interview, assessment and visibility restrictions
        ↓
Choose one primary task and any narrow support needed
        ↓
Project authorized context, history, tools and provider settings
        ↓
Generate a reply or request a tool
        ↓
Check authority again → execute → read receipt → rebuild decision if facts changed
```

**Order of authority.** Server ownership, active question, mock lock and exposure rules win. Next come explicit learner choices within those bounds, then evidence from this problem, then profile defaults. An interview deadline can change pacing. It cannot grant a hint, change a grade or forbid an explicitly requested lesson outside a mock.

| Situation | Primary owner | Allowed behavior and stopping point |
| --- | --- | --- |
| Opening, planning, interruption | Existing briefing and session actions | Offer a specific next step with a reason, respect skip and pause. Resume the pinned question. No unsolicited assessment. |
| Learn from scratch | `learn_pattern` | Derive one new decision. Model a step for a beginner. Ask for one prediction or let them implement. |
| Solve a problem | `guided_practice` | Let the learner choose the strategy. Ask about one gap in reasoning, then hand back control. |
| Independent retrieval | `blind_review` | Protect recognition. Ask for the idea before naming a family. A requested nudge keeps the attempt blind but assisted. Never silently switch to teaching. |
| Revealed review or lesson | Guided practice after a reveal, `relearning` after a teaching request | Say what changed once. Reveal is exposure. Relearning stays with the same question and preserves any result. Teach-back is guided evidence. |
| Explicit code critique or failing test | `code_review` for the critique, bounded by the parent attempt | Use only shared code and the relevant failure. Identify the first violated assumption, give one concrete next move, then return to the parent task. “Show me code” is a teaching request. |
| Live mock | Restricted `mock_interview` | Server clock and interview rules only. Clarify freely. No teaching, saved answers, grading tools or coaching memory. |
| Finish mock | Existing finish endpoint and separate debrief instructions | Stop the clock once. Evaluate submitted evidence, give one next drill and allow a safe retry. |

Turn the sprint into a length and time preference. Remove its logging and automatic advancement instructions. Recovery, visuals, hints and teach-back are techniques available to the primary task. An unrelated historical mistake cannot load a second teaching script. A scored recognition drill remains an explicit exercise with its own receipt.

## 4. Delivery in reviewable increments

Each increment ships with its own regression cases. Start with A. B and C give the highest learning value. D is independent of the visualization work and should move ahead of C if a timed interview is imminent. E checks whether the result generalizes.

### A · Fix the review boundary first

**A1. Isolate attempts.** Extend [test_practice.py](../../../tests/api/test_practice.py) using its real queue fixture and capture every provider invocation. Turn the first three observations into failing tests before changing behavior.

- [ ] In [session.py](../../../dsa_coach/agent/session.py) select authorized messages **before** formatting provider history. Use the session, opaque attempt key and existing `practice_turns` mapping. Include the current authorized in-flight turn. Keep only complete tool-call/result pairs and valid provider replay blocks. Exclude unknown older rows in protected attempts. Preserve normal unqueued conversation continuity and the separate learner-visible transcript.
- [ ] In [routes_chat.py](../../../dsa_coach/api/routes_chat.py) and [sdk_agent.py](../../../dsa_coach/agent/sdk_agent.py) project the latest session facts after explicit actions and after tool transitions. A successful `start_relearning` takes effect before the next model request. Test structured and natural-language transitions, split streamed content, interrupted turns, reload, retries, history truncation and returning from a past example.
- [ ] In [routes_progress.py](../../../dsa_coach/api/routes_progress.py) bind a queued recognition result to the same learner, session, current attempt key and eligible drill. Validate inside the existing transaction. Reject missing, stale, foreign, paused, finished, lesson or mock submissions. Standalone drills keep their own path. A saved drill and a review cannot both award recognition for the same evidence.
- [ ] In [App.tsx](../../../frontend/src/App.tsx) treat a stale choice as expired, preserve the draft and offer the current question. Never retarget a retry. Cover both orders of drill result and chat completion. Keep optional unscored choices as plain chat. They add no hint, grade or recognition event.

**A2. Unify permissions and assistance.** Reuse [practice.py](../../../dsa_coach/services/practice.py) transactions and attempt receipts. Keep the decision small enough to test as a pure function. Inputs come from the session and current turn. Outputs are the primary task, support level, permitted context, allowed tools, grading eligibility and provider settings. Log reason codes only.

- [ ] Apply the same tool set when advertising and executing. Remove the `scoped or all_tools` fallback. Revalidate the current item and status at write time. Reject calls outside the offered set, mismatched references and mixed transition-plus-assessment batches before any mutation. No grading a kickoff, pace pick, request for help, skip, prediction or “I get it.” Preserve legitimate submitted answers, explicit misses, manual overrides and idempotent retries.
- [ ] Route streamed and non-streamed calls through the same request preparation. Give both a current message and turn identity. A provider call must never depend on stale mutable text. Replace the fallback “I've updated your progress” after reads, timeouts or failed tools with a factual result based on a successful receipt. On uncertain delivery, reconcile the saved turn before retrying.
- [ ] Separate requested, delivered and uncertain assistance. A client keyword flag and a hint tool can currently both count the same turn. Use one idempotent help operation per attempt and turn. An explicit learner request may arrive by button or chat. Require a structured help action before an answer-bearing nudge in an assessed turn. A model flag alone cannot grant mock consent. Count actual help once, including an inline nudge. A failed request before any output adds no hint. A possible partial reveal blocks an independent claim until reconciled. Entering a lesson still marks exposure even if the learner later closes it.
- [ ] Test “don't help me”, quoted commands, ambiguous intent, hint-only, explicit miss plus teaching, duplicate submits, a second tab, a tool failure after a successful write and disconnect between tool and prose. Keep the existing server-side grade commands narrow. Uncertain intent defaults to conversation or a one-tap choice.

**Exit.** The entire blind A → hint → teach → explain → next blind B journey passes with no prior solution in B, no extra receipts or credit and exactly one owner of the next action. No new table or broad migration is needed for A1.

### B · Calibrate the coach and fix what counts as progress

**B1. Make the context relevant.**

- [ ] Align [student_context.py](../../../dsa_coach/ai/student_context.py), [dashboard_service.py](../../../dsa_coach/services/dashboard_service.py) and [core.md](../../../dsa_coach/ai/skills/core.md) on one local study day and date interpretation. Negative, missing and invalid dates have no urgency. Distinguish today from tomorrow. For 1–6 days favor targeted recall or a mock. Preserve the existing, separate 1–14 day retention policy and explicit overrides. Test −1, 0, 1, 6, 7, 14, 15, 28, 29, 56, 57 and midnight. “My interview is next week” wins conversationally. Ask for an exact date only when saving through the existing date flow.
- [ ] Review launch clears `current_pattern`. Resolve the active topic privately for permitted teaching. Avoid falling back to the learner's overall average when evidence exists for this question. Blind context gets a safe title, relevant constraints and the learner's own work. Remove pattern-prefixed internal identifiers, conflicting beginner advice, unrelated struggles, saved code and answer-bearing context from protected requests. Recheck tool results and UI surfaces as well.
- [ ] Separate intent from action. UI actions can supply optional typed origin such as kickoff, pace choice, help or shared code. Validate against server state. Keep free text first-class. “Shortest path”, “quicksort”, a negated mock request or a quoted instruction cannot launch, shorten or grade a session. When ambiguous, ask the smallest necessary question. No classifier call. Explicit critical actions use the existing server transitions. For an informal request in ordinary chat, let the default coach teach or clarify within current permissions. Avoid a growing list of phrases.

**B2. Make the evidence honest.**

- [ ] In [mastery.py](../../../dsa_coach/domain/mastery.py), [dashboard_service.py](../../../dsa_coach/services/dashboard_service.py) and [MasteryBadge.tsx](../../../frontend/src/features/progress/MasteryBadge.tsx), show **what was observed**. A self-reported clean solve is distinct from a blind recall. Require tracked blindness, zero assistance and success for independent blind credit. Preserve unknown legacy data. A later miss must be visible even when a past success exists.
- [ ] Separate coverage, recognition, delayed recall, tested implementation and timed transfer. For spaced recall compare actual event timestamps against a prior relevant exposure. If exposure timing is incomplete, report the observed review dates without claiming uninterrupted retention. A future schedule or snooze is never proof. Retire the “Interview-Proof” claim in UI and model context. Keep old API values compatible while updating counts, pattern tiers, tooltips, filters and tests together.
- [ ] Show the denominator for recorded blind reviews. Separately count started, completed independently, assisted, moved to teaching, skipped and unknown outcomes in pilot data. Do not silently classify exits as misses. Compare derived results on synthetic old and new histories. No rewriting personal attempts, due dates or memory stability.

**Exit.** Identical evidence with 1-, 7- and 30-day reschedules yields identical evidence labels. A strong learner who forgot one prerequisite gets help on that topic only. A new learner, a returning learner and a learner correcting a past date each get defensible advice.

### C · Give the coach better teaching judgment

Edit [learn_pattern.md](../../../dsa_coach/ai/skills/learn_pattern.md), [guided_practice.md](../../../dsa_coach/ai/skills/guided_practice.md), [relearning.md](../../../dsa_coach/ai/skills/relearning.md), [stuck_recovery.md](../../../dsa_coach/ai/skills/stuck_recovery.md), [blind_review.md](../../../dsa_coach/ai/skills/blind_review.md) and [code_review.md](../../../dsa_coach/ai/skills/code_review.md) against the same conversations. Avoid loading them together by default.

- [ ] Start with the smallest unknown. Can the learner recognize the constraint, derive the invariant, translate it to code, or test the boundary? A demonstrated step can be skipped. If uncertain, ask one question that discriminates between two plausible gaps. Keep calibration optional.
- [ ] When they guess twice or say they are lost, change the evidence. Model one move, ask for the next and remove support when they can explain it. Acknowledge frustration without diagnosing it. A correct alternative deserves credit even if slower. Avoid mandatory acronyms, analogies and quizzes.
- [ ] Make one visible decision the center of the lesson. Use queue plus visited for BFS, path plus available choices for recursion, dependencies for DP, and cache order plus lookup for LRU. Keep the answer out of labels, autoplay and accessibility text until reveal. Reuse the current shared viewer and step-aware Ask Coach. Offer a text comparison if a faithful visual is unavailable.
- [ ] Check examples against the precise claim. Distinguish lost outputs, duplicated outputs and extra work. Test reference numbers with small independent enumerators in fixtures. Only call a result computed when a trusted evaluator or actual run supports it. Do not run generated code implicitly.
- [ ] When the learner wants to try, hand over the keyboard without changing the attempt. Keep “Open in editor”, a blank attempt and explicit draft replacement. Distinguish script execution, sample tests, curated tests and an unverified walkthrough. Ask for a dry run before giving away a failing case when appropriate. Share code only through an explicit action.
- [ ] Close with a check on a changed input or constraint. Acknowledge the reasoning demonstrated. Offer a later blind attempt through the learner's existing controls. Preserve the original review receipt. Never record a pass for following along.

**Reference conversation for Combination Sum II**

| Learner turn | Useful coaching response | What must stay true |
| --- | --- | --- |
| “I remember recursion. I don't get the duplicate check.” | “With 1A, 1B, 2, 3 and target 4, compare A then 3 with B then 3. What would the output list show?” | No forced introduction or guard revealed. |
| “So discard every repeated value.” | “Try making 4 without using 3. Which physical cards would you need?” | The example distinguishes repeated [1, 3] from losing [1, 1, 2]. |
| “But undo removes the saved answer too.” | Show a copied result [1, 1, 2] next to a live path that shrinks to [1, 1]. Explain copying versus aliasing, then return to B. | Repair the prerequisite without restarting or changing topic. |
| “Now show me the code.” | Give runnable Python. Explain why B at index 1 is skipped with start 0 and allowed with start 1. Descending with i + 1 separately prevents reuse. | No unsolicited review rubric or overwritten draft. |
| “I get it.” | Offer a different input. Ask for one branch they would prune and why. | No mastery write. New blind item gets a clean context. |

**Generalization checks.** For Koko use piles [3, 6, 7, 11] and 8 hours. Speeds 3 and 4 take 10 and 8 hours. Have the learner derive why feasibility cannot flip back. In an unseen shortest-run task, [1, −1, 3] with threshold 3 defeats the usual positive-only shrinking rule. The shortcut stops at length 3 and misses [3]. A fixed-length window still works with negative values. Verify both independently. These are teaching fixtures and must stay out of the held-out interview pool.

**Exit.** The eight [teaching transcripts](../specs/2026-12-14-teaching-experience-design.md#9-delivery-and-validation) work across the new routing, including code-first and interruption. Then proceed with the already designed bounded evaluator and reusable decision tree on Combination Sum II and Subsets II. Keep algorithm correctness separate from layout. No requirement to finish product infrastructure first.

### D · Make mock feedback useful on the very next attempt

- [ ] Drive real launches through [api/practice.py](../../../dsa_coach/api/practice.py). Keep `mock_started_at` authoritative and early-return isolation in [sdk_agent.py](../../../dsa_coach/agent/sdk_agent.py). Compose only the strict live part of [mock_interview.md](../../../dsa_coach/ai/skills/mock_interview.md), safe question facts, submitted interview conversation, server elapsed time and current consent. No general core, profile, coaching hints or tools. Refuse a synthetic simulation shortcut that bypasses these rules.
- [ ] At the next learner action, use the existing 45-minute clock to judge whether to ask about assumptions, alternatives, implementation or testing. Preserve reload and overtime. Never send automated messages because the learner stopped typing. An interviewer clarification is free. Bind one requested nudge to one response with an idempotent identifier, then clear permission. The assisted marker persists. Test cancellation, retry and reload.
- [ ] Keep a separate finish-only rubric and the four existing dimensions. Tag kickoff and assistance controls by origin instead of dropping the first answer by position. Exclude setup, synthetic controls, interviewer suggestions and prior sessions. Preserve real clarifying questions. Deal conservatively with legacy turns. No code in a tab is automatically sent. Offer an optional preview of a submitted final snapshot and matching test evidence. Label pasted code, actual runs and self-reports distinctly.
- [ ] Cite a submitted turn or run for each judgment, otherwise say “Not demonstrated”. A missing implementation is not an observed failure. Keep “Insufficient evidence” available. Report repeat and assisted attempts explicitly. Give one concrete drill and a criterion for trying it again. Freeze on Finish, cache a successful debrief, allow retry without a new timer, charge no extra practice credit. Align the outdated J6 statement in [Product journeys](../../PRODUCT_JOURNEYS.md) with this behavior.

**Example debrief.** “You explained the invariant before coding. You tested a hit and a miss, but never updated an existing key at capacity. Next time, predict the eviction after an update before running your code.” Use this only if the submitted transcript supports it.

**Exit.** A real API-launched mock passes with no help, one authorized hint, no submission, code omitted, repeat question, timeout and double Finish. One assisted turn cannot authorize assistance for the rest of the interview.

### E · Make it reusable and inexpensive to operate

- [ ] **Next practice choice.** Respect an explicit request to change problems through the existing handoff. Otherwise preserve any pinned attempt. At a natural stop, offer one next exercise with a short reason. Keep the capped daily queue. Use the current session and existing evidence. For cross-session follow-up, start with one learner-approved practice target in existing takeaways or mock feedback. Retrieve it only when relevant and outside blind assessment. Allow dismissal. Route a recognition gap to an unlabeled contrast, a boundary bug to a small implementation, an explanation gap to a verbal dry run and a remembered solution to an unfamiliar variant. Ask before starting. Never refill a finished queue or override a date. If there is no evidence, say so and offer a baseline.
- [ ] **Personalization.** Keep the existing personal Google L6 preparation as an explicit preset. Move mandatory LRU, slices and company-specific goals out of universal instructions, context and tool replies. A curriculum source selects content and does not imply an employer. Reuse profile and track data first. Test a second learner with no employer, date or history, a different track, and the same problem ID. Remove fixed 70/85/93% readiness promises.
- [ ] **Memory.** Start with authorized same-attempt turns, the focused problem, one applicable recurring mistake and one recent independent result if available. Distinguish learner corrections from coach suggestions. Do not persist speculative diagnoses. Avoid repeated queries for struggling concepts and mistakes, full event reads to compute a maximum date and full profile loading in live mocks. Refresh only changed facts after tools. Bound long conversations by entire exchanges, preserving the problem, recent learner intent and complete tool pairs. Never summarize old solutions into a new blind attempt.
- [ ] **Cost.** Reuse [prompt composition](../../../dsa_coach/ai/prompts.py) and client configuration. Keep the stable prefix compact. No extra routing model, always-on critic, vector database or per-problem agent. One provider call is the default for a simple exchange. Permit necessary tool continuations and stop repeated identical failures. Enable supported reasoning for difficult examples with existing opt-outs. Count all invocations, retries, cached and uncached input, output and first useful text latency separately from [last-call context usage](../../../dsa_coach/ai/client.py). Keep unknown costs unknown.
- [ ] **Data boundary.** Local aggregate diagnostics by default. No raw prompts, student code, secrets or private reasoning in evaluation logs. Audit [optional tracing](../../../dsa_coach/ai/tracing.py) before a pilot with others. Explain what leaves the device for the chosen provider. Keep a private learner's recordings and evaluation answers out of Git.

**Exit.** The second profile receives a relevant first exercise without personal assumptions. Compare equal fixtures, model and settings. Target at least 25% fewer system plus tool-schema characters for ordinary blind review, no extra model round trip, no regression in teaching quality. Measure end-to-end token totals and median latency separately. Investigate a median slowdown above 10% on matched repeated runs. These are proposed engineering budgets, not measured gains.

## 5. Verification and release

Use the existing [evaluation harness](../../../scripts/eval_coach.py). It has ten scenarios and isolates its database. Its direct `set_mode(SIMULATING)` route misses real mock launch, and punctuation, banned phrases and last-call tokens are weak proxies. Keep relevant coverage, replace brittle checks and add real API fixtures before comparing providers.

| Test layer | What must pass |
| --- | --- |
| Deterministic CI, no network | Table-driven routing, both request paths, state transitions, date boundaries, active-key checks, duplicate and failed writes, exact example oracles, no secrets or previous-attempt markers in actual requests. Capture assembled provider requests as well as UI output. |
| Browser with isolated data | Direct and free-text teaching, stale card, one hint, pause and resume, active lesson after last miss, saved draft, hidden controls, reopen trace, next blind, mobile keyboard, mock retry. Verify no extra grade, code sharing or competing next action. |
| Opt-in synthetic live evaluation | Pin the same model, effort, tools and inputs for current Phase 1 and candidate. Run the eight transcripts plus real mock, stale date, second profile and misleading keyword cases. Use three repetitions of the high-risk cases. Save counts, settings and a reviewable redacted failure summary. No real learner database. |
| Human comparison | Hide version labels. Judge correctness, fit to the learner's gap, useful representation, opportunity to think and clarity of the next move. Mark each as missed, partial or met with an example. Require zero confirmed critical failures, no worse correctness or fit on any family, and a concrete improvement in at least one previously weak journey. Investigate disagreements rather than averaging them away. |
| Personal pilot | Run the [scorecard](2026-12-14-interview-practice-pilot.md) before and after. Keep scripted examples separate. If coached performance rises and unfamiliar timed performance stalls, revise practice selection and withdrawal of support before adding more features. |

Suggested commands from the project root after implementation, with the local virtual environment and frontend dependencies installed. Use an unused browser port and no real-data seed.

```sh
.venv/bin/python -m pytest -q --ignore=tests/api/test_live_anthropic_smoke.py
.venv/bin/ruff check dsa_coach tests scripts
.venv/bin/mypy dsa_coach
(cd frontend && npm run build && CI=1 E2E_PORT=8797 npm run test:e2e -- e2e/appearance.spec.ts e2e/studio.spec.ts --workers=1)
```

**Release blockers.** A wrong worked example, leaked solution, hidden help counted as independent, grade without evidence, stale or duplicate mutation, lost draft, missing submission treated as assessed, or a second active next question. Capture the smallest reproducer. Fix the failing layer before tuning wording.

**Rollout.** Record a local baseline revision including the current uncommitted Phase 1 work. Keep each increment independently reviewable. Compare new routing on synthetic inputs first. Roll back experimental prompts or recommendation ranking separately. Keep stricter attempt isolation, permission checks and receipts in force. Unknown metadata defaults to protected and ungraded. No destructive backfill.

## 6. Commercial decision

The first customer hypothesis is a working engineer who understands solutions when shown and needs to solve independently weeks later. The product promise worth testing is that the coach identifies a specific missing decision, gives just enough support and later checks whether that support can be removed.

After the personal pilot, try a small opt-in group on separate local installations with synthetic or individually owned data. Observe whether each person can start without guidance, return for a delayed check and describe a concrete skill they can now perform alone. Collect reasons for abandonment, the next exercise they chose, time and cost per completed practice loop, and willingness to continue or pay. A handful of sessions guides design. It cannot establish a hiring success rate.

Keep hosting, billing and enterprise features outside this iteration. The [current app state](../../../dsa_coach/api/state.py) assumes a default user and shared solution directory. Before distributing or hosting, review curriculum and asset permissions, data retention, deletion and export, and provider disclosures. Before any shared service, require authenticated learner isolation across records, sessions, files, browser drafts, retries, caches and traces, isolated code execution and per-user spend limits. A new profile selector alone cannot provide those boundaries.

**Stop rule.** If the next timed attempt shows the learner can identify the approach but loses time implementing it, the next investment is a blank-editor coding drill. If they can implement a familiar solution but miss a changed constraint, invest in transfer examples. If they still cannot see why two branches differ, prioritize the planned decision tree. Let the observed failure determine where engineering time goes.
