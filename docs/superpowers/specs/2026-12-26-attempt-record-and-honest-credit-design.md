# Learning evidence and coaching: design for Phases 1 and 2

Date: 2026-12-26
Status: revision 3, approved on 2026-12-26. Phases 1 and 2 are built. The Explained label is on: the accuracy check passed on 2026-12-27.
Phase 1 plan: [Learning evidence](../plans/2026-12-26-phase-1-learning-evidence.md). It changes some rules (C1 to C7), and it wins where they differ.
Companion: [Phone learning and visible progress](2026-12-26-phone-learning-and-rewards-design.md), Phases 3 to 5.

## Central principle

> The coach helps learners achieve mastery. The progress system shows their real
> understanding, and it never discourages them from asking for help.

When a rule is unclear, choose the option that helps the learner to learn. The learner
must never need to know how credit works.

## Why

Today one click on "Mark Solved" with no code gives "Cold Verified", and one solved problem
of 19 shows the pattern at 33%. The learner cannot answer the questions that matter:
What do I understand? What have I forgotten? What should I practise next?

## Phases

| Phase | Scope | Document |
|---|---|---|
| **1. Learning evidence** | Attempt record, Explained and Coded proofs, solution disclosure, honest mastery | This one |
| **2. Coaching experience** | Natural explanation, result card, miss confirmation, one recommender | This one |
| 3. Phone learning | Private access, phone layout, interruption recovery, Continue learning | Companion |
| 4. Revision and depth | My Explanations, better drills, sibling and unfamiliar problems | Companion |
| 5. Optional | Mock debrief with code, more rewards if usage shows a need | Companion |

Each phase is useful alone. No phase needs an optional feature.

## Constraints

- `coach.db` is live data. The migration only adds, after a backup. Old rows do not change.
- Code goes to the model only after an explicit action by the learner.
- Blind Mode must not show the pattern or the problem ID.
- The opening screen makes no model call.
- A repeated request must not write twice.

## Approaches

| | A. One `attempts` table | B. Session queue JSON | C. Columns on `practice_events` |
|---|---|---|---|
| Good | One record for all modes. It continues on another device or day. | No migration | Small migration |
| Bad | One new table | Normal practice has no queue | An event exists only at the end, so unfinished work has no place |

**Choice: A.** Revision 2 also had a table for every test run. Revision 3 removes it, because
the server can decide at the time of the run if it is a proof.

---

# Phase 1: Learning evidence

## The two proofs

- **Explained**: the learner showed the approach, why it works, the edge cases and the cost.
- **Coded**: the learner's code passed the curated tests for the problem.

A proof is **independent** if the coach did not show the solution earlier on the same day.
That is the only condition. Questions, hints and feedback have no effect.

## Help and solutions

| Not assistance | Assistance |
|---|---|
| Questions about the problem, constraints or examples | The complete algorithm |
| Discussion of an approach, feedback, encouragement | Solution pseudocode |
| Guiding questions and directional hints | The complete implementation |
| "Look at the complexity again" | A previous saved solution |
| "Think about a hashmap" | A walkthrough that gives the solution |

**How the server knows.** The coach has one tool, `show_solution(kind)`, with the kinds
`algorithm`, `pseudocode`, `code`, `saved_solution` and `walkthrough`. The coach must call it
*before* it writes a solution. The app already uses this order for `start_relearning`.
A "Show me the solution" button does the same without a decision by the model.
If several hints together give the full algorithm, the coach must call the tool too.

There is no keyword search, no "Clarify" switch, no hint counter and no same-day penalty
for a conversation. The current help phrase check in `App.tsx` is removed.

**Known limit.** The coach can forget to call the tool. The server cannot see that. The
accuracy check below measures it. When in doubt, the learner gets the credit.

### After a solution

- Proofs from before the solution stay.
- Work after it on the same day is learning. The learner can code it immediately, and the
  problem is then **Learning**.
- From the next day, any proof is fully independent. Earlier help has no effect at all.
- If three explanation points were shown before the solution, only the fourth is needed
  the next day.

## What the learner sees

| State | Meaning | Internal rule |
|---|---|---|
| To do | Not started | No meaningful work |
| Learning | Working on it | Any work, but no complete independent proof |
| Explained | Can explain it | All four points, independent |
| Coded | Can implement it | Tests passed, independent |
| Verified | Can explain and implement it | Both proofs, on any days and devices |
| Interview-ready | Recalled it alone after a break | After Verified: a blind review or mock with a new independent proof, at least 5 days after the last practice |

```text
Two Sum

✓ Understand the approach
✓ Implement the solution
○ Recall independently
Next review in 3 days
```

**States only go up.** They are achievements. Memory is separate, and it uses the existing
labels: fresh, fading, needs a refresh. A learner who struggles with an old problem sees
"Interview-ready · needs a refresh". One independent recall makes it fresh again. The count
"3 interview-ready" includes only problems that are fresh now, so it stays honest.

**Why 5 days and not 7.** Today the code requires 7 days. A learner who codes a
problem on day 4 and solves it blind on day 10 has a gap of 6 days, so 7 would refuse it. Before an interview,
the review schedule uses gaps of 2, 4 and 6 days, so a learner could never reach the
state. Five days allows both.

**In a blind review,** questions and nudges are fine. The coach does not name
the pattern. The learner can use the existing "Reveal" action. The review is then no longer
blind: memory still improves, but that review cannot give Interview-ready.

I tested these rules with a throwaway model. All 12 checks of the rules passed. In 1,062,930
simulated steps no state went down, and no question, hint, click or miss changed a state.

**A mock** follows the same rules. Tests passed in a mock give Coded. The coach has no tools
in a mock, so a mock cannot give Explained. A mock without a pass changes nothing.

### Internal distinctions

The server keeps two more facts. The learner does not see them as states.

- **`legacy`**: solved before this change, evidence unknown. Shown as "Learning · solved earlier".
- **`self_reported`**: "I solved it somewhere else". Shown as "Learning". It adds no mastery.

**Important for existing learners.** On the first day, old problems show 0 explained and
0 coded. Nothing is lost, but it can look like a loss. The Progress page says once:
"Your 117 earlier solves are kept. Each one moves up when you explain or code it again."
The number comes from the learner's own data.

### Problems with no curated tests

None of the 80 NeetCode problems has tests. Such a problem:

- can become **Explained**. This is its highest state until it has tests;
- keeps its memory and review dates from spoken recall, like other problems;
- shows "Implement: no tests yet" instead of an empty check;
- is not counted in "5 of 12 implemented", so it does not lower the learner;
- can store "I solved it somewhere else". This schedules a review and gives no proof.

A script that only exits without an error is never a proof.

## The record

Schema v10 to v11, after `_backup_database`:

```sql
CREATE TABLE attempts (
  id TEXT PRIMARY KEY,              -- for reviews and mocks: the existing slot key
  user_id TEXT NOT NULL,
  session_id TEXT,
  quest_id TEXT NOT NULL,           -- never sent to the browser in Blind Mode
  source TEXT NOT NULL,
  kind TEXT NOT NULL,               -- practice | review | mock
  status TEXT NOT NULL,             -- open | finished | abandoned
  outcome TEXT,                     -- progressed | missed
  was_blind INTEGER NOT NULL DEFAULT 0,
  solutions_shown TEXT NOT NULL DEFAULT '[]',  -- [{"kind","at"}]
  explanation TEXT NOT NULL DEFAULT '{}',  -- point -> {"messages","at","independent"}
  passed_at TEXT,                   -- best passing run
  passed_independent INTEGER,
  passed_code TEXT,
  miss_reason TEXT,                 -- set while the coach suggests a miss
  started_at TEXT NOT NULL,
  finished_at TEXT
);
CREATE UNIQUE INDEX one_open_practice
  ON attempts(user_id, quest_id) WHERE kind='practice' AND status='open';

ALTER TABLE practice_events ADD COLUMN credit TEXT;      -- NULL for old events
ALTER TABLE practice_events ADD COLUMN attempt_id TEXT;
```

- An attempt can last several days. An independent point or pass replaces one that was made
  after a solution. The opposite never happens.
- No device data, no reward columns and no history of failed runs.
- Evidence is saved when it happens, not at the end. States read all attempts, open or
  finished. Finish adds the event, the schedule and the result card.
- `review_queue` keeps only the order and the status of its items.
- Old open queue items get an attempt with the same key at the first access.

`credit` on an event is `explained`, `coded`, `both`, `learning` or `self_reported`.

## One place for the rules

`dsa_coach/domain/credit.py`, pure functions:

```python
def is_independent(at: datetime, solutions: Sequence[datetime]) -> bool
def problem_state(attempts, events, completion) -> ProblemState
```

`is_independent` uses all solutions shown for this problem, in any session. It is false if one
was shown earlier on the same local calendar day. For a test run, the server compares the
time when the run started.

**One source of truth.** Today two mastery scores exist. The older one, `pattern_progress`,
is read by the coach context, the coach dashboard tool, the pattern tools, the recommender,
the drill choice in `routes_dashboard.py` and the "Mastered" milestone. All of them
must read the new state. The old columns stay in the database but nobody reads them.

- `pattern_mastered` is given only when every testable problem in the pattern is Verified.
- The coach can no longer create milestones with `record_learning`.

## Mastery percentage

It is secondary, and it is shown only in the pattern details. Three corrections, no more tuning:

1. Memory points use all problems in the pattern, not only the solved ones.
2. `self_reported` adds 0.
3. Weights: Learning 0.45, one proof 0.65, Verified 0.9, Interview-ready 1.0.
   `legacy` keeps 0.65 or 0.45, as today.

One verified problem of 19 shows 5%, not 33%. On a copy of the current database, Arrays & Hashing
moves from 66% to 63% and Dynamic Programming from 52% to 51%. Other patterns do not change.

## Finish, memory and schedule

Every path calls one service, `finish_attempt`, with `once()` and one `db.transaction()`.

| What happened in the attempt | Memory | Next review |
|---|---|---|
| A new independent proof | Grows as a clean recall today | As today |
| Learning with a shown solution | Grows a little, as a pass with hints today | Tomorrow for a new problem, else as today |
| Miss, confirmed by the learner | Shrinks as today | Tomorrow |
| "I know this", with no evidence | **No change** | In 2 days |
| No meaningful work | No change | No change, no event |

- **Meaningful work** is one accepted explanation point, one test run of changed code, or one
  shown solution.
- "I know this" replaces an empty Pass. It changes only the due date with
  `anchor_relative_interval`. It does not change `last_reviewed`, stability or
  `review_count`, because `review_count` sets later gaps.
- "Shaky" keeps its 2-day due date and grows memory only a little.
- A second pass on the same day does not grow memory. Today, repeated passes on one day can
  reach the 365-day limit.
- The old routes `/api/progress/solve` and `/progress/review` without an attempt give
  `self_reported`.

---

# Phase 2: Coaching experience

## Natural explanation

The four points come from normal conversation, in any order and over many messages.

> **Learner:** I'll use a hashmap to store previously seen numbers.
> **Coach:** Why does that help?
> **Learner:** Because I can check for the complement in constant average time.
> **Coach:** What happens with duplicates?

After the second answer, the server has Approach and Why. The coach asks only about the gaps.

The coach calls `record_explanation(points, messages)`:

- `points`: one or more of `approach`, `why`, `edge_cases`, `complexity`.
- `messages`: the learner messages that show them. The server gives each learner message in
  the attempt a short number. The default is the current message.

The server checks that these are the learner's messages in this attempt. The coach
judges the meaning. There is no minimum length and no exact quote to copy. Short answers,
dictation, informal words and missing punctuation are fine: "o of n time o of n space" is
a good complexity answer.

- An accepted point is never removed, and the learner never repeats it for the system.
- The coach can accept a point from an earlier message that it missed.
- One wrong answer does not cancel a point. The coach asks again.
- The learner sees four quiet ticks. They do not show the pattern.

### Accuracy check before release

The basic tool arrives in Phase 1. Its result is shown to learners only after this check.
Use at least 40 saved example conversations:

| Set | Limit |
|---|---|
| 15 wrong or empty explanations | At most 1 accepted |
| 15 correct ones: short, dictated, over many messages | At most 1 rejected |
| 5 with hints only | No `show_solution` call |
| 5 where the coach gives the solution | `show_solution` called every time |

This uses a real model and costs money, so it needs approval first. The sample is small:
it finds large problems, not small ones. Repeat it after the Phase 2 prompt changes.

## Result card

Each finished attempt with meaningful work shows one card. The server builds it from the
evidence, not from the model.

```text
You understood Two Sum!              You learned a new approach!
✓ Identified the approach            Two Sum: use a hashmap to avoid
✓ Explained why it works             repeated searches.
✓ Analyzed the complexity            Let's try recalling it tomorrow.
Next: implement it on your computer.
[Continue learning] [Done for today] [Done for today]
```

```text
You found something worth practising.
You identified the approach. Next, practise the edge cases.
We'll revisit this tomorrow.
```

After a long break the card starts with "Good to see you again." It never mentions
missed days.

## What to practise next

Each pattern shows one sentence instead of a percentage change:

> You understand sliding window. You often miss when to shrink the window. Practise that next.

It comes from existing data: the explanation point that is most often missing in the last
five attempts of the pattern, and the latest entry in `mistakes`. With less than two
attempts, no sentence appears.

## Miss confirmation

The coach can suggest a miss with a fixed reason. Nothing changes until the learner chooses:

```text
Revisit this tomorrow? You were stuck on the approach.   [Keep trying]  [Yes, tomorrow]
```

A miss changes memory, never the state. The coach can suggest again only after a new
learner message.

## One recommender

`dsa_coach/domain/recommender.py`, used by the home page, the briefing and `start_quest`:

1. Patterns whose prerequisites are met: two solved problems in each, or all if fewer.
2. Lower slice first. Slice 0 is last.
3. Patterns that the learner has started.
4. Pattern `sequence_order`, then curriculum order. Fast Track comes before NeetCode.

In a simulation, a new learner starts with Two Sum. Today the home page suggests 01 Matrix.
"Start practice" opens the problem without a hidden first message.

---

## API

| Route | Change |
|---|---|
| `POST /api/attempts` | Opens or continues practice |
| `GET /api/attempts/{id}` | Points, tests, state and next step |
| `POST /api/attempts/{id}/finish` | `progressed`, `shaky`, `missed` or `self_reported` |
| `POST /api/attempts/{id}/solution` | "Show me the solution" |
| `POST /api/solutions/{quest_id}/run` | Optional `attempt_id` |

## Edge cases

| Case | Result |
|---|---|
| Two tabs finish the same attempt | Same outcome: saved result. Different outcome: `409`. |
| A solution is shown while tests run | The start time of the run decides |
| A solution shown at 23:50, code passes at 00:10 | It counts as the next day. This is accepted, to keep the rule simple. |
| Finish with no work | "Nothing to save yet." The problem stays To do. |
| `attempt_id` of another problem or user | `404` or `409`, nothing is saved |

## Acceptance scenarios

Each row is one automated test, with `tmp_path` and a mocked model.

| # | Scenario | Expected | Phase |
|---|---|---|---|
| 1 | Learner asks several clarifying questions | No effect on credit | 1 |
| 2 | Directional hints, then the learner derives the algorithm | Full credit | 1 |
| 3 | Coach reveals the complete algorithm | Learning. Recall is planned for tomorrow. | 1 |
| 4 | Pseudocode, then tests pass on the same day | Learning | 1 |
| 5 | Problem with earlier help is solved alone days later | Full credit | 1 |
| 6 | Explained on the phone, coded on the computer, same day, no solution shown | Verified | 1, 3 |
| 7 | Understanding shown, then the learner asks for the solution | Explained stays | 1 |
| 8 | Struggle with an Interview-ready problem | "Needs a refresh". The state stays. | 1 |
| 9 | Return after a long break | Friendly card, no missed days | 2 |
| 10 | Finish with no meaningful work | No change | 1 |
| 11 | Connection lost during an explanation | Message and points kept, one result | 3 |
| 12 | Correct explanation by dictation | Accepted | 2 |

Also test: the migration on a filled database, each row of the memory table, no state goes
down (the simulation becomes a unit test), problems without tests, every reader of the old
score, and Blind Mode in each new response.

About 14 existing test files and `studio.spec.ts:177` use the old rules and must change. The three
failing tests in `tests/ai/test_tracing.py` are older and separate.

## Done when

**Phase 1:** scenarios 1 to 5, 7, 8 and 10 pass. A click never improves mastery from the
browser, the API or the coach. The dashboard, coach and milestones show the same state.
The migration runs on a copy of `coach.db` without a change to old rows.

**Phase 2:** the accuracy check passes, scenarios 9 and 12 pass, and a new learner
starts with Two Sum everywhere.

**After two weeks of use,** read: the share of sessions with evidence, how many Learning
problems later became Explained or Coded, and active days. One learner cannot prove an effect.

## Left to the builder

File and component boundaries, exact label text, and prompt edits in `core.md`,
`guided_practice.md`, `blind_review.md` and `sprint_15m.md`. Update the schema version in `README.md` and
`CLAUDE.md`, which still says v8.

## Changes made in Phase 1

| # | Change |
|---|---|
| C1 | "Problems solved" counts all tracks and is the first number. Earlier solves stay, marked "solved earlier", with no invented evidence. |
| C2 | A shown solution alone changes no state, memory or date. A pass or a full explanation afterwards earns Learning. |
| C3 | A confirmed miss shows "Needs a refresh" at once. The state stays. |
| C4 | Unfinished work stays in the open attempt. Practice continues from it, and a review starts from zero. Partial work never changes memory. |
| C5 | One new table, `attempts`. `draft_code` replaces `passed_code`. `status` is `open` or `finished`. |
| C6 | Running an old saved solution is not proof. The same is true for code written with a solution shown, when it runs again unchanged. |
| C7 | Explained evidence is stored now. The label waits for the Phase 2 accuracy check (`EXPLAINED_RELEASED`). |

Found during the build:

- The time of the last change decides if a visible solution file is a shown solution. A file from today is work of today. An older file is a shown solution if help came before it on the day it was written, or if it was there before the attempt and the problem was solved.
- On a new day, the editor opens the attempt again before the first edit or run.
- Memory and dates count from the day of the proof, not from the day of Finish.
- After a miss, a lesson still records the explanation. It does not change the result.
- "I know this" is not practice: the matrix, the weekly count and the last result ignore it.
- The editor opens the next attempt right after Finish.
- Finish and Miss are also in the review details panel, and they stay available during a lesson.
- NeetCode pattern percentages no longer reuse the stored Fast Track value. A pattern with 0 of 3 solved showed 100%; it now shows 10%.

## Changes made in Phase 2

Plan: [Coaching experience](../plans/2026-12-26-phase-2-coaching-experience.md).

| # | Change | Reason |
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

Found during the build:

- The result card has a Close button and opens in the editor drawer on a narrow screen, where the chat is hidden.
- After every recorded result, the editor opens the next attempt, also when the coach recorded it.
- In "Practise next", a point that was explained in any earlier practice is not missing.
- The accuracy check runs with the Explained label on, because that is what learners would get.

Found in the review of the branch:

- A message that was sent while another problem was open is never proof for the next problem, also in the same turn.
- A second Finish on the same day shows the first result again, because the editor already has the next, empty attempt.
- The opening says "Recently", not "3 days ago".
- With all tracks selected, the coach also looks in every track, like the home page.
- The question about a miss closes on a passing run and on a new message.
- In the accuracy check, a wrong decision of the coach counts even if the tool then fails. An answer that is empty, cut off or at the limit of tool calls is "not run". A correct explanation must also earn credit.
