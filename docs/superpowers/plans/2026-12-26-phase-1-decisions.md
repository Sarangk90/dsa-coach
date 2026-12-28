# Phase 1: decisions made during the build

Each line gives the decision, the reason and the cost if it is wrong.
The plan is [here](2026-12-26-phase-1-learning-evidence.md).

## Task 1

- Attempt is a pydantic BaseModel, not a dataclass — every storage model is pydantic — cost if wrong: none for callers (same attribute access; copy with model_copy).
- test_memory_decay's hard-coded v10 backup name now uses SCHEMA_VERSION — the version moved, the rule did not — cost: none.

## Task 2

- accept_points/accept_run (pure) live in credit.py and the Task 4 service calls them — the simulation then tests the real merge rules — cost: two more functions in the interface.
- while EXPLAINED_RELEASED is off, a full explanation (assisted or not) has evidence `partial` (weight 0), state Learning — C7 keeps explanations out of percentages; 0.45 for an assisted one and 0 for an independent one would be unfair — cost: percentages do not move for explanations until Phase 2.
- code_digest ignores comments, docstrings, imports and top-level calls — else adding a print to an old saved solution makes a problem Coded (C6) — cost: a change only in a module constant is not seen as new code.
- the 5-day gap counts from the later of the previous event and both proofs — evidence can exist without a Finish — cost: slightly stricter in that rare case.
- earlier_solve is also true when completion.completed_at is older than the first event — JSON-migrated solves have no events, and a later claim must not hide them — cost: none known.

## Task 3

- a claim on a problem solved before events existed keeps its memory (plan: "None if all events are self_reported") — the claim must not erase an earlier solve — cost: none known.

## Task 4

- a shown digest blocks a run only in the same attempt or on the same day, and Blank Slate (open_practice blank=True) clears it; the exposure itself stays — the plan compared with every digest ever shown, so a learner who rewrites the same Two Sum from memory in a review got "nothing", and rewriting after viewing could not earn Learning (C2) — cost: a pasted old solution after Blank Slate counts as work (not detectable anyway).
- the learner's own code that passed independently today is not recorded as a shown saved solution — else Finish, then explaining on the same day, would count as assisted and block Verified — cost: none known.
- record_solution_shown also works on a finished attempt — it is exposure, not proof; relearning after a miss must still count for today — cost: none.
- no IntegrityError retry in open_practice — read and insert run in one BEGIN IMMEDIATE transaction, so the race cannot occur; the two-tab test proves it — cost: none.

## Task 5

- "I know this"/"Shaky" with a full proof in the attempt keeps the proof's credit — evidence decides, not the button — cost: none known.
- a claim on a day that already has a result does not move the date (message then shows the real date) — plan table "any result... no change" — cost: "I know this" right after a miss does not postpone the review.
- `event_type` is "solve" only when the problem becomes solved, else "review" — the matrix shows "solve" as "first solved", so a missed new problem must not be one — cost: none known.
- record_result got `passed` and `recognition_recorded`; FinishResult got `memory_summary`; review() got `outcome` — needed by the solved flag, the drill receipt and the queue label — cost: wider signatures.
- the record_review tool moved to finish_attempt now, not in Task 7 — review() changed its result here, and the suite must stay green — cost: none.

## Task 6

- evidence and practice finish do not take the session lock — the chat stream holds that lock for the whole reply, so Run would hang; each write is one DB transaction — cost: none known.
- the solution route in a queue uses the same `relearn` action, so the coach also enters its teaching mode — one path for "show me" — cost: the relearning card appears too.
- a run after the mock clock stops is `ignored` — otherwise it could add late proof — cost: none.
- `POST /progress/solve` with success=false records a miss — a failure must never become a claim — cost: none.
- click test asserts "never higher" until Task 8 replaces the score formula, then exact equality — cost: none if Task 8 tightens it.

## Task 7

- show_solution in a queue only records the solution; Blind Mode stays on — the learner's own "show me" (route or start_relearning) ends it; credit is already "learning" after it — cost: none known.
- complete_quest has no time or success argument — the evidence decides; the app no longer stores minutes per solve from the coach — cost: weekly minutes stay lower.
- during a lesson the coach still cannot call record_review; the learner uses the Finish button — the relearning skill has no grading — cost: one click.
- the 80% milestone test is removed with its rule; Task 8 adds the new milestone rule and test.
- prompt section `<quest_integrity>` is now `<learning_evidence>`; two prompt tests changed with it — cost: none.

## Task 8

- get_pattern_standings and PatternStanding live in dashboard_service, next to get_pattern_roadmaps — mastery_service holds get_problem_states and is_mastered; the plan's place made a circular import — cost: none.
- compute_pattern_mastery has no overdue_count — with recalls, nothing used it — cost: none.
- one proof (coded or explained) counts half for blind recognition when no blind review exists, the same as an old solve — cost: a few points of the secondary percentage.
- the unused 4-stage ladder is removed from the API — no screen reads it, and it was a second mastery model — cost: none known.
- "next problem" skips a missed problem — it returns as a review tomorrow; start_quest by pattern gives it only after all untried ones — cost: none.
- the coach context shows score, solved and coded counts in place of BEGINNER/PROFICIENT labels — cost: none known; the scaffolding tier line stays.
- click test now asserts exact equality (Task 6 TODO closed); milestone rule tested (Task 7 TODO closed).

## Task 9

- found while wiring the drawer — code written with a shown solution and run again unchanged on the next day became independent proof. record_run now records the digest of a helped pass; Blank Slate still clears it. Test RED→GREEN — cost: a learner who retypes the same code the next day in an unfinished attempt without Blank Slate gets Learning; the next review gives the proof.
- due, schedule and matrix rows also carry earlier_solve, for the badge "Learning · solved earlier" — cost: none.
- own unfinished code in the solution file was counted as a "shown solution" when the editor opened again on an earlier-solved problem — open_practice now ignores a file changed during an attempt with no help; test RED→GREEN — cost: an old saved file edited outside the app before any exposure is recorded counts as own work.
- the drawer opens the next attempt right after Finish, not at the next run — else new edits would look like a saved solution — cost: one empty open attempt per finished problem.
- Finish and Miss are also in the review details panel, and the drawer buttons stay during a lesson — a taught question could not be finished otherwise — cost: one more button.
- Finish result banner also shows inside the drawer below 1024 px, and "Show me the solution" closes the drawer there — the drawer covers the chat on a small screen — cost: none.
- a claim label says "Not checked yet · Next review <date>" when the kept date is not 2 days away — the fixed text would contradict the date — cost: none.
- "Coded on your own" and "Estimated recall" are for the selected track; "Problems solved" is for all tracks — the API gives them so — cost: a reader may expect one scope.

## Task 10

- NeetCode pattern percentages fall a lot on the live copy (Two Pointers 100→10) — the old code showed the stored Fast Track pattern_progress value for patterns with 0 solved; the breakdown was already 10 in the old code — the new number is correct — cost: the user sees lower NeetCode numbers.
- docs/PRODUCT_JOURNEYS.md still describes hint-based passes and "Cold Verified"; the plan does not list it — left for a separate update — cost: one outdated planning document.
- real_data_smoke.spec.ts was already outdated (button name, reload after +2d); updated with no product change — cost: none.

## After the final review

- all six minors entered the fix pass — each changes what the learner sees or an approved clarification (C3, C4, Review Focus 3) — cost: larger fix pass, no second review.
- the day after help, the editor shows the helped code, so a rewrite counts as independent only after Blank Slate — recall with the solution on screen is not recall — cost: a learner who deletes the code by hand gets Learning that day.
- a review tab where the learner chose View Saved and left open overnight can still give Coded after a small edit — rare; reviews start blank — cost: one false Coded. (Closed: the editor opens the attempt again on a new day. Queued reviews never show the saved file.)
- accepted the reviewer's "Declined to judge" list — each is a documented limit or belongs to Phase 2.
