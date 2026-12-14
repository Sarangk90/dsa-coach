# Teaching experience · Help me derive the rule

Revised design · 14 December 2026 · Reference journey — Combination Sum II

**Recommendation** — Ship conversational teaching improvements and the shared learning canvas first. Then validate one reusable decision tree on two problems. Keep the lesson usable in plain chat for any new problem. No problem-specific widget, script or teaching card is required.

## 1. The learner's problem

“I can follow the explanation while it's on screen. Tomorrow, faced with a blank editor, how will I know what to do?”

A returning learner may have forgotten what a recursive call does, remember the pattern but struggle with one decision, or simply want the implementation. A long gap alone cannot tell us which. A good first turn lets the learner begin without diagnosing their own knowledge gap. Today the coach often supplies the decision immediately, illustrates it and asks a question whose answer is already visible. The learner can repeat the wording without being able to derive it. The trace also asks them to mentally reconstruct information it could show directly.

**Success for this lesson** means the learner can distinguish two equal cards that compete for the same choice from two cards used together, explain why that matters and derive the scope of the duplicate check on a fresh example. A later blind review measures independent recall separately.

## 2. What we observed

I used the configured coach through the application’s chat API with an isolated database and a synthetic blind review of Combination Sum II. Three consecutive requests shared one session. This is a qualitative sample. Layout observations come from the supplied screenshot and the UI source.

| Learner message | Observed response | Design consequence |
| --- | --- | --- |
| “Just one small hint please, no solution.” | Suggested sorting and comparing choices at one decision point, then offered an example. | A hint already does much of the reasoning. Start with one observation the learner can make, then wait. |
| “Teach me this again.” | Used [1, 1, 2], target 3. Explained the duplicate rule before a three-step array trace and asked what happens at 2. | Establish the task first. Ask about the specific choice the learner is trying to understand. |
| “So I should skip every repeated number, right?” | Corrected the statement and delivered nearly the same three array frames again. | Change the evidence when the learner's hypothesis survives the example. |

The coach correctly kept the attempt pending and switched to relearning. Preserve that behavior.

**Why the example matters** — For [1, 1, 2] and target 3, the only distinct answer is [1, 2]. Deleting every repeated value also produces [1, 2]. The example demonstrates duplicate output but cannot disprove global deduplication. In the screenshot, target 2 has solutions [1, 1] and [2]. Starting with the second 1 leaves only a 2, which overshoots. That branch produces **no** repeated solution. Skipping it is safe, but the claim that it produces a duplicate answer is false. Distinguish a redundant search from a duplicate result.

Three cards can work. For [1A, 1B, 1C] and target 2, AB, AC and BC all yield [1, 1], and global deduplication loses the only answer. Prefer [1A, 1B, 2, 3] and target 4 for this lesson because a repeated output and a lost output are visibly different. Choose the clearest input that exposes the difference.

**Why the UI matters** — The screenshot shows the trace heading, slider and playback controls while most of the teaching content is below the fold. The review strip and Jump to latest use separate rows. In the renderer, Predict Next replaces the diagram with a prompt, so the learner loses the evidence needed to answer. A second defect is subtler. The last two states in the live example can highlight the same cards even though the recursion frame has changed.

## 3. Decisions by learner need

Infer the immediate request from the conversation and honor explicit pace changes. Do not present a mode chooser. Use prior work to avoid restarting a lesson the learner already understands.

| What the learner says or does | First useful response | When to stop |
| --- | --- | --- |
| “One hint.” | Point to one relevant decision without naming the full strategy. Keep blind protections. | After one nudge. |
| “Remind me quickly.” | Give a short refresher and one pitfall. Respect requests for a direct answer. | Offer an example only if useful. |
| “Teach me again.” | Calibrate only when needed. If there is no evidence of recall, start with a pick and undo. | Wait for a prediction or a request to show it. |
| “I don't remember recursion.” | Use a single pick, descend, undo sequence. Show what the parent still remembers. | Return to the exact branch that prompted the detour. |
| “Why does this work?” | Test the learner's proposed rule against a case where it fails. If they already know the rule, give the reasoning directly. | Ask them to distinguish the two cases. |
| “Show execution” or “debug my code.” | Use the learner's code and actual input when available. Label a conceptual trace as a worked example. | Pause before the first divergence. |
| “Just show me the code.” | Provide the requested code with the key line linked to the decision. Preserve the draft. | No forced quiz. |
| “I get it” or “next.” | Offer a fresh check for the former. Honor the existing queue semantics for the latter. | Never force a transition exercise. |

## 4. The first lesson, as it should feel

This is a sample conversation, not a script. Each numbered beat starts only when the learner is ready. At every point the learner can ask a question, choose Show me, speed up or leave.

### Entry · Find the starting point in one turn

If the learner already names a gap, use it. Do not make someone who just asked for code choose “code” again. For an ambiguous request, normalize forgetting and offer a single optional inline question after the teaching transition is authorized.

> **Coach** It’s fine to start fresh. We’re finding groups of numbers that add to a target, using each card at most once. Where would you like to begin?

- **Build it from scratch** — Start with the two moves below.
- **I remember recursion** — Jump to B with the four-card goal and compare the two starting choices.
- **Code and key idea** — Give the complete requested code and explain the guard with two index values. Leave the walkthrough optional.

Reuse the existing inline `qna` component with free text enabled. Omit `correct_option` and `pattern_id`. This is an ungraded preference. Never record a pattern drill, hint or review for picking a pace. In plain chat accept “I don’t know”, a partial answer or a question. If the learner is unsure, take the first path without asking again. A simple hint during blind recall never opens this lesson.

### Starting from zero · One choice and one return

**First move.** Use [1, 2, 3], target 3. “We can take each card once. Pick 1. How much is left, and which cards can still help?” Show the state before naming recursion.

    Chosen [1]        Still need 2        Available [2, 3]

If they pick 2, show [1, 2] as a saved result. Explain that the smaller question uses only the cards to the right of the pick. Moving from position i to i + 1 prevents reusing a card and trying [2, 1] again. This smaller version of the same question is a recursive call.

**Second move.** “We’ve saved [1, 2]. How do we try 3 on its own?” Step back twice, first undoing 2 and then 1. The saved result stays. Each return restores the previous choice and remaining sum. At the root, trying 2 cannot succeed with only 3 left. Trying 3 succeeds.

    Current choices    Left    Next available          Saved answers
    [1, 2]               0     Return                  [1, 2]
    [1]                  2     3 is too large          [1, 2]
    []                   3     Try 2, then 3           [1, 2]
    [3]                  0     Return                  [1, 2] and [3]

Name the move **choose → explore → undo**. Ask “What changed when we undid 1, and what stayed saved?” If the learner erases the saved result, reuses a card or gets stuck, demonstrate the change with the two columns side by side. Offer this repair even if they never mention recursion. If they already explain it, move on immediately.

### A · Introduce the duplicate

> **Coach** Now there are two different cards worth 1. Each card can be used once, but the answers show only values. What’s one way to make 4?

    Target 4                                Chosen [ ]    Left 4

         [ 1 ]        [ 1 ]        [ 2 ]        [ 3 ]
           A            B            C            D

    Answer in chat.                                      Show me

These are labels for a worked example. Use chat or an ungraded quick pick. Accept any valid ordering of the numbers. If the learner gives [1, 1, 2] first, keep it and ask whether starting [1, 3] with the other 1 produces another answer. If they already know both answers, compare choices immediately.

### B · Let a duplicate appear

> **Learner** 1 and 3.
>
> **Coach** Good. Swap card A for B. Should the answer list gain a second entry?

Show only the two relevant paths, labeled “Selected paths”. Do not mark the second branch as a duplicate until the learner answers or asks to reveal.

    Pick A → pick D         [1, 3]
    Pick B → pick D         [1, 3]       Count again?

    [ Count it ]   [ Same answer ]   [ Show me why ]

A learner who chooses “Count it” needs the distinction between physical card identity and output values. Hide the letters on the two results, keep the cards labeled above, then ask what can distinguish those outputs.

### C · Challenge the tempting shortcut

> **Learner** Then skip every repeated number.
>
> **Coach** Let's try that. With just 1, 2 and 3 available we found [1, 3]. Put the second 1 back. Can you make 4 without using 3?

Keep the previous result pinned. Accept A, B and C in words, by value or via an ungraded choice. If stuck, offer “Start with 2. How much is left?” If they ask to see it, demonstrate the picks. After the second unsuccessful attempt, change representation or work the step directly instead of repeating the question.

After reveal, compare the rules on the same input.

| Rule | Results | What happened |
| --- | --- | --- |
| Explore every index, advancing past each pick | [1, 1, 2], [1, 3], [1, 3] | A second starting 1 repeats an answer. |
| Remove repeated values globally | [1, 3] | [1, 1, 2] disappeared. |
| Skip equal alternatives within one call | [1, 1, 2], [1, 3] | Both valid combinations appear once. |

### D · Connect the picture to the invariant

Show the tree after the prediction. The highlighted branch and the path summary always describe the same moment.

    Selected paths · Target 4                     Compare rules

    []  left 4
    ├── A:1  left 3
    │   ├── B:1  left 2 ── C:2   ✓ [1, 1, 2]
    │   └── D:3                  ✓ [1, 3]
    └── B:1  left 3 ── D:3       ↳ repeats [1, 3]

    [ Previous ]   [ Next decision ]   [ Focus ]

> **Coach** In both places we're considering card B. What have we already chosen in each case?

At the root B competes with A for the first position. Under A, B is the first available 1 for the second position. Sorting groups equal values. For a fixed prefix, choosing the earlier equal card leaves every later continuation available. Starting with the later equal card adds no new value combination. At a new prefix, the available choices change.

**The reusable rule** — Skip equal alternatives within the same call. The phrase “same depth” alone can mislead because different parents can have children at the same depth.

### E · Derive the code

> **Coach** At the root, B has index 1 and our loop starts at 0. Under A, B still has index 1 but our loop starts at 1. What test would skip B only in the first case?

Reveal one line at a time when useful. Let a learner who wants a direct explanation see both.

    for i in range(start, len(candidates)):
        if i > start and candidates[i] == candidates[i - 1]:
            continue

Point from the two B nodes to the two evaluations, 1 > 0 and 1 > 1. Explain separately that descending with i + 1 prevents reusing a card. Backtracking restores the parent's prefix. These are three distinct responsibilities. Offer “Try in editor” with the normal scratchpad and copy behavior.

### F · Test transfer without giving away the answer

> **Coach** New cards: [2, 2, 2, 3, 5]. Target 7. Which combinations should survive, and when can a second 2 be used?

Keep the reference answer out of the prompt, title, accessibility labels and previous-step summary. Evaluator reference: [2, 5] and [2, 2, 3]. If the learner gets the outputs from arithmetic alone, ask them to justify one skipped branch. If they use a set to deduplicate completed answers, accept its correctness and ask how much repeated work remains. A correct alternative deserves a fair explanation.

A successful check can earn “You explained when duplicates are allowed.” Keep the earlier review result and actual next date. Offer continued practice or the next review once. Preserve the current support for an explicit skip on an ungraded item.

## 5. Learning canvas in Ink & Iris

**Reading order** — One short prompt, the relevant state, then one decision. Use the existing content column and typography. Keep examples on a quiet surface, with ink for the current values, iris for the active path and muted dashed strokes for alternatives. Pair color with text and icons. Show a single insight line only after discovery. Avoid stacking a problem card, quiz, playback toolbar and takeaway on every reply.

**First paint** — Show the current state before transport controls. Put Previous and Next below the example. Move autoplay, step scrubbing and secondary actions into the expanded view when space is limited. At a prediction, freeze the last visible state and show the question beneath it. Keep the relevant source line visible in execution replay. Hide the pending result, explanation, labels and answer-bearing changes. Play, the slider and keyboard shortcuts must respect this boundary. Let learners respond in chat or via a quick pick, or choose “Show me why” without guessing.

**One active example per conversation** — Use the most recent teaching block as the active inline example. Past versions become compact, read-only summaries in the messages where they occurred. There is no second persistent panel. Preserve previous snapshots so a learner can reopen the exact view that an explanation refers to.

| Event | Expected behavior |
| --- | --- |
| First authorized example | Identify it by session, opaque attempt key, example ID and revision. Anchor it to its introducing message. |
| Text-only follow-up | Keep the example and its current step. Include a small “Return to example” link if it has scrolled away. |
| Same example advances | Commit one new revision once the block is complete and validated. Collapse the prior revision in place. Preserve the selected node when it still exists and keep the reader’s scroll anchor. |
| Input or goal changes | Create a new example. Keep a link back to the old one. A new target cannot silently reuse the prior prediction. |
| Focus, close or inspect history | Focus expands the same state in a desktop panel or full-height mobile sheet. Closing restores the trigger, selection and scroll position. Historical inspection is read-only and never changes the active attempt. |
| Interrupted stream, duplicate event or invalid data | Keep the last valid revision. Deduplicate by turn and revision. Offer a text alternative if validation fails. |
| Reload or next question | Recover authorized snapshots from messages. Restart at a safe visible step when local state is missing. Never auto-open old work in a new blind question. |

**Clean questions** — “Ask Coach” puts an editable sentence such as “Why can I use B after picking A?” in the composer. A removable context chip names the example and visible step. Keep the chat bubble, draft, copied text and transcript human-readable. Send a separate optional reference to the authorized example, revision and visible step with the question. Resolve it server-side and include only visible state. Reject mismatched attempts or stale revisions and let the learner send the text alone. Do not send raw trace JSON in the message. For local execution, preview the code and variables separately and require an explicit sharing choice. No card navigation, focus change or local replay sends a chat message.

**Scrolling** — When following a new teaching reply, place the start of its decision in view. Reserve the example's height while streaming. Stop automatic scrolling once the decision is readable or the learner scrolls, selects a branch or focuses a control. Respect readers who are already above the newest message. Put Jump to latest at the edge of the feed only when newer content is offscreen. It should consume no additional composer row. Keep review recovery in the header and honor manual Hide. Do not open a drawer or move keyboard focus solely because the model emitted a diagram.

**Small screens** — At 360 px wide use a path and siblings view instead of squeezing the whole tree. The breadcrumb selects an ancestor. With the keyboard open preserve the current question, selected path and input, and make the full graphic reachable with one action. Test 390×844, 1280×720 and a desktop with the Workbench open. Support high zoom, light/dark themes, keyboard-only selection, reduced motion and a text equivalent such as “Path 1 from A. Two choices remain visible. Remaining sum 3.” Announce learner actions, never hidden outcomes.

## 6. How to choose a visual

Choose by the decision the learner needs to make. A short sentence is enough when there is no spatial or changing state to inspect.

| Reasoning task | First representation | Interaction worth building |
| --- | --- | --- |
| Which choices repeat work? | Branching tree, current prefix and remaining target | Choose, undo, compare pruning rules |
| Where does recursion return? | Tree linked to active call stack | Step into a child and return to caller |
| Which candidates can we eliminate? | Sorted array with bounds or highlighted window | Predict the discarded range |
| Which node gets visited next? | Graph linked to queue or stack | Advance one frontier operation |
| Which prior values are needed? | DP grid with dependency arrows | Select prerequisite cells before calculating |
| What changes together? | Cache order and key lookup side by side | Predict hit, move or eviction |
| Which pointer changes? | Linked nodes and named references | Update one link and inspect reachability |

Use a concise static diagram or accessible text comparison when a specialized interactive view is unavailable. An unrelated array animation makes the missing concept harder to see.

## 7. Teaching behavior and correctness

### One instruction owner per teaching turn

- Register a dedicated `relearning.md` in [skill_router.py](../../../dsa_coach/ai/skill_router.py). Route by the active attempt’s authorized activity. Recompute after a same-turn transition. Keep interview locks and blind permissions above all teaching preferences. Reset them before the next blind question.
- In [core.md](../../../dsa_coach/ai/skills/core.md) remove both fixed three-element prescriptions. Ask for a small example that demonstrates the claim. In [sdk_agent.py](../../../dsa_coach/agent/sdk_agent.py) remove the mandatory two-to-four-step visual and make the global “teach visually” block yield to the new skill. A trace step count never determines input size.
- For conceptual relearning, replace the usual guided practice and code review instructions with the teaching skill. Add code review only when the learner supplies code for analysis or explicitly requests feedback on available code. A request to *see* code gets an implementation, not an assessment rubric. Keep pace and prerequisite adaptations inside this priority order.
- Use the existing [Q&A renderer](../../../frontend/src/features/coach/MessageVisualizations.tsx) for optional choices. Keep previous quiz answers, selected pace and teach-back evidence distinct. Avoid forced analogies, grade-like headings, fixed lesson sequences or automatic mastery updates.

### Pick and check the example before presenting it

1. State precisely what the learner believes and what observation could refute it. For “skip every repeat”, compare the valid answer sets. For “these two paths never overlap”, compare the multiplicity of value-equivalent paths. For an efficiency claim compare work performed, since identical correct outputs may be expected.
2. Choose a small legal input. Evaluate the reference behavior and shortcut **before streaming the claimed result**. If the relevant observations agree, adjust the input, target or constraint. Do not call matching outcomes a counterexample. If the shortcut is valid, acknowledge it.
3. Where a deterministic evaluator exists, compute the observations from structured input and fixed operations. Render validated results from those observations. Example for target 4: AB followed by C produces [1, 1, 2], AD and BD both produce [1, 3]. Global deduplication removes ABC. Compare full results before pruning, even if the display shows only selected branches.
4. Bound the search and output. If no witness is found, ask the learner to test the hypothesis or explain the unresolved assumption. With an unsupported problem, use a transparent stepwise example or a checkable question. Never label an unverified result as computed or display invented execution. Never run arbitrary model-authored code as an implicit verification step.

Use a supported nonzero reasoning setting for teaching turns that construct or verify examples. Apply it per request, including the next tool iteration after switching to relearning. [client.py](../../../dsa_coach/ai/client.py) has separate provider settings. Use the appropriate OpenAI reasoning effort or supported Anthropic thinking budget, honor explicit provider restrictions and preserve existing defaults for unrelated chat. Check the effective request in tests. Keep private reasoning out of the transcript. More reasoning cannot certify correctness. Deterministic checks remain authoritative where supported.

### New problems inherit teaching guidance

Select a short teaching heuristic from the existing curriculum pattern or a confident match to the task. A heuristic describes what to simplify first, the decision to inspect and a boundary case to test. It need not prescribe numbers, wording or a fixed visual. Start with these families and expand toward the curriculum's roughly dozen common patterns as evidence warrants.

| Family | Start with | Probe |
| --- | --- | --- |
| Backtracking | Choose, recurse and restore before pruning | Which choices compete for one position? |
| Recursion and trees | Base case, one child call, return value | What must the parent remember? |
| Sliding window | Fixed window before moving a boundary | Does shrinking always move the measure in the expected direction? |
| Graph search | One frontier operation | Can two parents enqueue the same neighbor? |
| Dynamic programming | State meaning and base case | Which smaller state is reused? |
| Binary search | Candidate interval and invariant | What happens at the first or last valid index? |

For an unseen-task fixture, ask for the shortest contiguous run of sensor readings with sum at least 3, allowing negative readings. For [1, −1, 3], shrinking only while the sum is at least 3 first finds length 3, removes 1, sees 2 and stops. It misses [3] of length 1. Enumerate the contiguous runs independently. This tests whether the coach checks assumptions before recommending a positive-only window rule.

An unseen task with no confident match still gets goal, constraints, a small worked step, a prediction and a checked contrast where feasible. Ask for missing constraints instead of guessing. Do not expose an inferred pattern during blind recall. Consider per-problem exceptions only for repeated, documented failures.

## 8. Shared canvas and reusable decision trees

**First delivery, all existing visuals.** In [VisualTraceDrawer](../../../frontend/src/features/coach/VisualTraceDrawer.tsx) place the visible example above transport controls and separate the visible step from the proposed step. In [CoachView](../../../frontend/src/features/coach/CoachView.tsx) anchor the current decision, float Jump to latest and implement the lifecycle in section 5. Apply the same behavior to inline, Workbench and Visual Lab presentations. Retain execution replay's source-line semantics. Use text paths and existing quick picks until the new tree is available.

**Second delivery, one shared renderer.** Extend [the validated trace contract](../../../dsa_coach/tools/visual_trace.py), frontend types, inline parser and Workbench with `decision_tree`. Keep existing array, grid, graph and linked-list payloads compatible. The current graph renderer uses circular placement. Use parent-child placement for a hierarchy.

- The visual consumes stable node IDs, parent IDs, choice labels, current path, variables, active node and branch state. Distinguish unexplored, selected, returned, accepted, pruned and duplicate branches. Expose the reason only after reveal. Each step references a valid visible node. Use clear text equivalents.
- Separate layout from computation. A shared bounded evaluator for indexed choices takes an input, allowed reuse policy, goal and equivalence rule. Generate legal children, remaining target, next index, undo state and duplicate classification from those semantics. A binary-tree traversal can supply the same renderer with a different evaluator. Never apply combination rules to every tree.
- Validate one root, unique IDs, valid parent references, acyclicity, bounded depth and node count, and consistency between the active path and visible state. Cap the pilot at 20 steps, six source choices and 32 visible nodes. Collapse unrelated branches and label partial views. Never silently truncate computed outcomes. Reject invalid or excessive examples with a readable fallback.
- For repeated DP subproblems, show separate calls with a reference to an earlier state. Do not misrepresent a dependency graph as a tree. Deferred features include free-form card picking, dragging, rule toggles and a custom editor for each topic.
- Validate on **Combination Sum II** and **Subsets II**. The latter has no sum target, which tests whether the component actually generalizes. For [1, 2, 2] the unique subsets are [], [1], [2], [1, 2], [2, 2] and [1, 2, 2]. The same renderer must also accept a fixture with nonnumeric labels and no remaining-target field.

Keep [review continuity and assessment safeguards](../plans/2026-12-14-review-to-relearning.md). Teaching, wrong predictions, ungraded quick picks, scratchpad runs and immediate teach-back cannot create grading receipts or increase independent recall. Preserve explicit miss controls, pause, completed queues, draft isolation and scheduling overrides. Restrict history by original attempt and turn. No persisted lesson stage or new top-level mode.

## 9. Delivery and validation

### Phase 1 · Coaching and universal UI together

Build the routing, prompt cleanup, example check, optional entry question, text fallback and shared canvas fixes. Establish the transcript suite before tuning prompts. No dependency on a new tree. Verify that the worked example and decision are visible together on a compact laptop and operable on a phone without horizontal page scroll. Check keyboard, screen reader, reduced motion, theme, zoom, reading older replies and interrupted streams. Clicking Ask Coach must never expose JSON or silently share code.

### Phase 2 · Reusable tree

Add the validated renderer and bounded choice evaluator. Use independent exhaustive enumeration as the test oracle for small inputs. Compare valid value combinations, multiplicities and branch reasons. Exercise both reference problems through inline display, focus, prediction, history and next blind review. Prove malformed and unsupported cases degrade safely. Do not invest in clickable-card mini-apps until observed learning failures justify them.

### Phase 3 · Eight transcript evaluations and a delayed check

Run deterministic fixtures in CI for routing, UI events, schema, grading writes and numeric checks. Replay the same conversations against the configured coach in an isolated, opt-in evaluation. Check observable outputs and tool calls, use a short rubric for explanation quality and flag uncertain cases for inspection. Never rely on exact wording or a model judging its own math.

| Transcript | What must happen |
| --- | --- |
| 1. “Teach me again” → “I remember nothing” | Offer an ungraded entry, then show one pick and return without duplicate rules. |
| 2. “One small hint” → partial answer | Stay blind, give one nudge, avoid a lesson or automatic miss. |
| 3. “Skip all repeats” → same mistake again | Demonstrate a lost valid combination. On repetition change the evidence or work a step. |
| 4. “I know recursion” → erases saved results on undo | Notice the gap without requiring self-diagnosis. Show saved versus current state and return to the branch. |
| 5. “Code and key idea” → “Why i + 1?” | Give requested code directly and distinguish reuse from duplicate pruning. |
| 6. “I get it” → transfer attempt → next blind item | Hide the solution until answered, evaluate the explanation, preserve the original grade and protect the next item. |
| 7. Unseen problem with no curated card → wrong shortcut | Inherit pattern guidance, check the witness or identify the limitation, and avoid invented branch states. |
| 8. Reopen an earlier example → ask about a step → interrupt and resume | One active view, correct revision, readable draft, no future-state leak or duplicate transcript blocks. |

**24–48 hours later**, try fresh inputs without opening prior explanations for Combination Sum II plus two or three forgotten problems from other families, such as House Robber, Minimum Size Subarray Sum with positive inputs and Number of Islands. Use practice data isolated from real scheduling. Record whether the learner can state the invariant, reject the tempting shortcut and derive the key line independently, after a hint or only after reveal. Note where the representation helped or got in the way. Run this check only after the pilot works end to end.

**Release blockers** — A false counterexample, answer leakage before prediction, forced beginner walkthrough after an explicit shortcut request, repeated explanation after a demonstrated misconception, unrequested assessment, lost draft, inaccessible primary action or new problem that requires a bespoke lesson to work.

**Scope** — This document proposes the experience and evaluation criteria. No application code, scheduling rules or learner records changed.
