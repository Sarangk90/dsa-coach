# Phase 1: Learning Evidence Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The server records what the learner explained and coded, and mastery and memory come only from that record.

**Architecture:** One new table, `attempts`, holds the evidence for practice, reviews and mocks. Pure functions in `domain/credit.py` decide credit and state. One service, `finish_attempt`, writes the event, memory and schedule. Every screen, tool and milestone reads the same state.

**Tech Stack:** Python 3, FastAPI, aiosqlite (SQLite WAL), pytest, React 19, TypeScript, Playwright.

**Spec:** [Learning evidence and coaching, revision 3](../specs/2026-12-26-attempt-record-and-honest-credit-design.md), Phase 1 only. Where this plan and the spec differ, **this plan wins** (see "Changes to the spec").

## Global Constraints

- Asking for help never costs credit. Only a shown solution matters, and only for the rest of that local calendar day.
- States only go up. Memory is separate, and it can go down.
- Learner states: `to_do`, `learning`, `explained`, `coded`, `verified`, `interview_ready`. Add no others.
- Interview-ready needs a gap of at least **5** days after the last practice.
- One new table only. No new scores, badges or reward columns.
- `coach.db` is live data. The migration only adds, after a backup. Old rows do not change. Never invent evidence for old solves.
- Code goes to the model only after an explicit learner action. The opening screen makes no model call.
- Blind Mode must not show the pattern or the problem ID in any new response.
- Standalone writes use `self._write_guard()`. Multi-table writes use `async with db.transaction():`.
- Tests use `tmp_path` and a mocked model. Code has 88-character lines and double quotes.
- Commit messages do not mention an AI co-author. If signing fails, use `git -c commit.gpgsign=false commit`, tell the user, and do not push.

## Changes to the spec

| # | Decision | Effect |
|---|---|---|
| C1 | Solved total is a primary number | `total_solved` counts all tracks, so it shows 117. Today the page shows only the selected track (91/93). Independent proof is a second number. |
| C2 | A shown solution alone changes nothing | It is stored in `solutions_shown`. State, mastery, memory and schedule stay the same. A pass or a full explanation afterwards earns `learning`. This replaces spec scenario 3 and the "shown solution" part of "meaningful work". |
| C3 | A confirmed miss shows **Needs a refresh** at once | Today a miss still reads 100% on the same day, and "fresh" for 3 to 210 days, because the calculation uses only elapsed time. |
| C4 | Partial work is defined | See the table below. |
| C5 | Smaller table | `draft_code` replaces `passed_code`. `miss_reason` waits for Phase 2. `status` is only `open` or `finished`. |
| C6 | Re-running an old saved solution is not proof | 20 solved problems have a saved solution and tests. If its tests pass, one click on Run would make a problem Coded. |
| C7 | The Explained label waits for the Phase 2 accuracy check | The evidence is stored, and it moves memory and dates now. `EXPLAINED_RELEASED = False` keeps it out of states, percentages and milestones. So the highest visible state in Phase 1 is **Coded**. |

### Partial work (C4)

Partial work is at least one accepted explanation point, or one test run of changed code, without a full proof.

| Question | Rule |
|---|---|
| Is it kept? | Yes: the points and the latest code, in the attempt, on any later day or session |
| What does the learner see? | Learning. No new state. |
| Must accepted points be repeated? | No. In practice, only the missing points are needed. |
| Does it change memory, mastery or dates? | No. "Finish" saves it and the attempt stays open. |
| In a review? | One point is not a recall. The review needs all four points or a passing run in that attempt. |

### Memory and schedule

| Result | Memory (stability) | Next review | Event |
|---|---|---|---|
| Independent proof, new problem | Starts at 4.0 days | 1 day | `explained`, `coded` or `both` |
| Independent proof, known problem | Grows as a clean recall today | Current cadence | same |
| Proof after a shown solution | New: 1.5 days. Known: grows as a pass with hints today | New: 1 day. Known: current cadence | `learning` |
| Any result, when a result (not a claim) already exists for that problem today | No change | No change | Yes |
| Shaky, with a proof | Grows as a pass with hints | 2 days | as the proof |
| Confirmed miss | Shrinks as today. Current recall is 0. | 1 day | `success=0`, `credit` NULL |
| "I know this" / "I solved it somewhere else" | No change. New problem: 1.0, shown as `unseen` | 2 days | `self_reported` |
| Partial work, or only a shown solution | No change | No change | None |

- "New problem" means no earlier result except a claim (`self_reported`).
- A miss is the exception to the "today" row: the first miss of a day always applies.
- A passing run marks the problem as solved in every row, also when memory does not change.

**Needs a refresh** ends with an independent recall on a **later calendar day**. Assisted work and a claim do not end it.

## Review Focus

1. **The app is upgraded while a review is open.** The open question continues, and its result is saved once. (Task 4)
2. **Learner runs an old saved solution without changes.** The tests run normally, but nothing is proved. (Tasks 2 and 4)
3. **Code has a syntax error or times out.** The last good draft is kept. (Task 4)
4. **Two tabs open the same problem.** Both get the same attempt, not a `500`. (Task 4)
5. **Learner runs code after Finish.** The run works, and the saved result does not change. (Task 6)

## Files

| File | Responsibility |
|---|---|
| `dsa_coach/storage/db_attempts.py` (new) | Read and write `attempts` |
| `dsa_coach/domain/credit.py` (new) | Independence, credit and state. No I/O. |
| `dsa_coach/services/attempts.py` (new) | Open, record evidence, finish |
| `dsa_coach/services/mastery_service.py` (new) | One state for every reader |
| `dsa_coach/api/routes_attempts.py` (new) | `/api/attempts` |
| `dsa_coach/tools/evidence.py` (new) | `show_solution`, `record_explanation` |
| `domain/memory_decay.py`, `domain/mastery.py`, `services/progress_recorder.py`, `services/practice.py`, `services/dashboard_service.py`, `agent/sdk_agent.py`, `frontend/src` | Changed as each task says |

## Sequence and safety

```text
1 storage -> 2 rules -> 3 memory -> 4 evidence -> 5 finish -> 6 API -> 7 coach -> 8 readers -> 9 screens -> 10 release check
```

- Tasks 1 to 5 only add code. The old paths still work after each one.
- Tasks 6 to 9 switch the paths. Do not merge to `master` between them.
- **Work in a git worktree.** `DEFAULT_DB_PATH` is relative to the checkout, so a worktree never opens the live `coach.db`. Do not run `python coach.py` for this branch in the main checkout before Task 10 passes: the first start migrates the live database.
- Baseline before Task 1: `pytest` gives 381 passed and 3 failed. The 3 failures are in `tests/ai/test_tracing.py`, and they are older. No task may add a failure.

---

### Task 1: Storage and migration v11

**Files:**
- Create: `dsa_coach/storage/db_attempts.py`, `tests/storage/test_v11_attempts.py`
- Modify: `dsa_coach/storage/db.py` (version, mixin, `_run_versioned_migrations`), `storage/models.py`, `storage/db_quests.py` (`add_practice_event`, `get_practice_events`)

**Interfaces:**
- Produces: `Attempt` dataclass with the columns below. `solutions_shown: list[dict]`, `explanation: dict[str, dict]`, datetimes as `datetime | None`.
- Produces: `PracticeEvent.credit: str | None = None`, `PracticeEvent.attempt_id: str | None = None`, and the same two keyword arguments on `add_practice_event`.
- Produces on `Database`: `get_attempt(attempt_id) -> Attempt | None`, `get_attempts(user_id, quest_id=None) -> list[Attempt]` (oldest first), `get_open_practice(user_id, quest_id) -> Attempt | None`, `insert_attempt(a) -> None`, `update_attempt(a) -> None`.

```sql
CREATE TABLE IF NOT EXISTS attempts (
  id TEXT PRIMARY KEY,              -- reviews and mocks: the existing slot key
  user_id TEXT NOT NULL,
  session_id TEXT,
  quest_id TEXT NOT NULL,
  source TEXT NOT NULL,
  kind TEXT NOT NULL,               -- practice | review | mock
  status TEXT NOT NULL,             -- open | finished
  outcome TEXT,                     -- progressed | shaky | missed | self_reported
  was_blind INTEGER NOT NULL DEFAULT 0,
  solutions_shown TEXT NOT NULL DEFAULT '[]',  -- [{"kind","at","digest"}]
  explanation TEXT NOT NULL DEFAULT '{}',      -- point -> {"message_id","at","independent"}
  passed_at TEXT,
  passed_independent INTEGER,
  draft_code TEXT,                  -- latest run of changed code
  started_at TEXT NOT NULL,
  finished_at TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS one_open_practice
  ON attempts(user_id, quest_id) WHERE kind='practice' AND status='open';
CREATE INDEX IF NOT EXISTS idx_attempts_quest ON attempts(user_id, quest_id);
-- practice_events: add credit TEXT, attempt_id TEXT, only if missing
```

- [ ] **Step 1: Write the failing tests.** Add a helper `make_v10(path)`: create a `Database`, seed one completion, two events, one session with an open `review_queue`, one mistake and one milestone, then drop `attempts` and the two new columns and set the version to 10. Add `snapshot(path)`: every row of every v10 table, with v10 columns only.

```python
async def test_v11_keeps_every_old_row(tmp_path):
    path = tmp_path / "coach.db"
    await make_v10(path)
    before = snapshot(path)
    async with Database(path) as db:
        assert await db._get_schema_version() == 11
        assert await db.get_attempts("default") == []
        assert {e.credit for e in await db.get_practice_events()} == {None}
    assert snapshot(path) == before
    [backup] = (tmp_path / "backups").glob("coach.db.v11_premigrate.*.bak")
    assert snapshot(backup) == before

async def test_v11_second_start_changes_nothing(tmp_path): ...
    # connect twice: one backup file, same snapshot

async def test_failed_backup_stops_the_migration(tmp_path, monkeypatch): ...
    # _backup_database raises OSError: connect raises, version stays 10, no attempts table

async def test_failed_migration_rolls_back_and_can_run_again(tmp_path, monkeypatch): ...
    # raise after CREATE TABLE: no attempts table, version 10. Remove the patch: version 11.

async def test_one_open_practice_attempt_per_problem(tmp_path): ...
    # a second open practice insert raises IntegrityError; a finished one or a review does not
```

- [ ] **Step 2:** Run `pytest tests/storage/test_v11_attempts.py -v`. Expected: FAIL, version is 10.
- [ ] **Step 3:** Set `SCHEMA_VERSION = 11`. Add `_migrate_v11_attempts()` and call it inside `async with self.transaction():` when `current < 11`, after the v10 step. Run statements one at a time with `execute`; `executescript` commits and breaks the rollback. Do not add `attempts` to `SCHEMA_SQL`.
- [ ] **Step 4:** Add `Attempt`, `AttemptMixin` and the two event fields.
- [ ] **Step 5:** Run `pytest tests/storage tests/domain/test_memory_decay.py -v`. Expected: PASS.
- [ ] **Step 6:** Commit `feat(storage): add attempts table in schema v11`.

---

### Task 2: Credit rules

**Files:**
- Create: `dsa_coach/domain/credit.py`, `tests/domain/test_credit.py`, `tests/domain/test_credit_simulation.py`

**Interfaces:**
- Consumes: `Attempt`, `PracticeEvent`, `QuestCompletion`.
- Produces:

```python
POINTS = ("approach", "why", "edge_cases", "complexity")
SOLUTION_KINDS = ("algorithm", "pseudocode", "code", "saved_solution", "walkthrough")
INDEPENDENT_CREDITS = frozenset({"explained", "coded", "both"})
INTERVIEW_READY_MIN_DAYS = 5
EXPLAINED_RELEASED = False

@dataclass(frozen=True)
class ProblemState:
    state: str            # one of the six learner states
    evidence: str         # key of EVIDENCE_WEIGHT
    solved: bool          # completion exists and completion.success
    earlier_solve: bool   # solved before v11, evidence unknown
    points: tuple[str, ...]   # accepted independent points, all attempts

def is_independent(at: datetime, solutions: Iterable[datetime]) -> bool
def code_digest(code: str) -> str | None        # sha256 of the AST without docstrings; None if it does not parse
def is_changed_code(code: str, starter: str | None, shown_digests: set[str]) -> bool
def attempt_credit(attempt: Attempt, others: Sequence[Attempt]) -> str | None
def has_partial_work(attempt: Attempt) -> bool
def problem_state(attempts, events, completion, *, explained_released: bool = EXPLAINED_RELEASED) -> ProblemState
```

`EVIDENCE_WEIGHT`: `none` 0, `self_reported` 0, `partial` 0, `learning` 0.45, `legacy_assisted` 0.45, `legacy` 0.65, `explained` 0.65, `coded` 0.65, `verified` 0.9, `interview_ready` 1.0.

Rules that the signatures do not decide:

- `is_independent` is false only if a solution time is earlier than `at` on the same local date.
- `is_changed_code` is false if the code does not parse, has only stub functions, or its digest is in `shown_digests` or equals the starter.
- `attempt_credit`: *explained* needs all four independent points in this attempt. For `kind="practice"` it is also true if this attempt adds the last missing point to the points of `others`. *coded* needs `passed_independent`. Both give `both`. Without an independent proof, a pass or all four points give `learning`. Otherwise `None`.
- `problem_state`: `explained` uses the union of independent points from all attempts. `interview_ready` needs a blind successful event with an independent credit, at least 5 days after the previous event that is not `self_reported`, and both proofs dated before that event's day.
- `evidence` is the key with the highest weight that applies. An earlier solve is one with an event where `credit` and `attempt_id` are NULL, or with no events. It is `legacy` or `legacy_assisted` by today's rule in `classify_problem_mastery`.
- State `learning` means: a completion exists, or an attempt has partial work or a pass. A shown solution alone stays `to_do`.

- [ ] **Step 1: Write the failing tests** (`day(n)` returns 09:00 on day n; `attempt(...)` builds an `Attempt`):

```python
@pytest.mark.parametrize("shown, at, expected", [
    ([], day(1), True),
    ([day(1)], day(1, hour=10), False),
    ([day(1, hour=10)], day(1), True),          # shown later
    ([day(1, hour=23, minute=50)], day(2, hour=0, minute=10), True),
])
def test_independence(shown, at, expected):
    assert is_independent(at, shown) is expected

def test_solution_alone_is_not_progress():                                  # C2
    result = problem_state([attempt(shown=["algorithm"])], [], None)
    assert (result.state, result.evidence, result.solved) == ("to_do", "none", False)

def test_partial_practice_needs_only_the_missing_points():                  # C4
    first = attempt(points=["approach", "why"], at=day(1))
    second = attempt(points=["edge_cases", "complexity"], at=day(4))
    assert attempt_credit(first, []) is None
    assert attempt_credit(second, [first]) == "explained"

def test_one_point_in_a_review_is_not_a_recall():                           # C4
    known = attempt(points=POINTS, at=day(1))
    review = attempt(kind="review", points=["why"], at=day(8))
    assert attempt_credit(review, [known]) is None

def test_unchanged_saved_solution_is_not_work():                            # C6
    assert is_changed_code(SOLUTION, STARTER, set())
    assert not is_changed_code(SOLUTION, STARTER, {code_digest(SOLUTION)})
    assert not is_changed_code(STARTER, STARTER, set())
    assert not is_changed_code("def solve(:", STARTER, set())

def test_explained_label_waits_for_release():                               # C7
    a = attempt(points=POINTS, passed=True)
    assert problem_state([a], [], None).state == "coded"
    assert problem_state([a], [], None, explained_released=True).state == "verified"
```

  Also test: the day 1, 2, 4 and 10 example gives `interview_ready` (with release on); a gap of 4 days does not; an old clean solve gives `learning`, `legacy`, `solved` and `earlier_solve`; `self_reported` on a legacy solve keeps weight 0.65.

- [ ] **Step 2:** In `test_credit_simulation.py`, run all sequences of 4 from these 10 actions, for a new and an old problem: show solution, one point, four points, passing run, failing run, finish, miss, "I know this", wait 6 days, blind review with a pass. After each action, assert that the state rank did not go down. Rank: `to_do` 0, `learning` 1, `explained` and `coded` 2, `verified` 3, `interview_ready` 4.
- [ ] **Step 3:** Run `pytest tests/domain/test_credit.py tests/domain/test_credit_simulation.py -v`. Expected: FAIL, no module `credit`.
- [ ] **Step 4:** Implement `credit.py`.
- [ ] **Step 5:** Run the same command. Expected: PASS, in less than 20 seconds.
- [ ] **Step 6:** Commit `feat(domain): add evidence and credit rules`.

---

### Task 3: Current memory after a miss

**Files:**
- Modify: `dsa_coach/domain/memory_decay.py`, `dsa_coach/services/dashboard_service.py` (all 3 calls of `completion_retrievability`), `dsa_coach/domain/mastery.py`
- Modify: labels in `UpNextTab.tsx` and `PatternsTab.tsx`: "Rusty" becomes "Needs a refresh". The API value stays `rusty`.
- Test: `tests/domain/test_memory_decay.py`, `tests/services/test_phase4_mastery.py`

**Interfaces:**
- Produces: `needs_refresh(events: Sequence[PracticeEvent]) -> bool`
- Produces: `current_recall(completion, events, today=None) -> float | None`. It gives `0.0` if `needs_refresh`; `None` if there are events and all are `self_reported`; otherwise `completion_retrievability(completion, today)`.

**Warning:** use `current_recall` only to show and to score. `update_stability` must still receive `completion_retrievability`. With the value 0, a 30-day memory that is missed and then recalled the next day would grow to 33.6 days, not 19.06.

- [ ] **Step 1: Write the failing tests**

```python
@pytest.mark.parametrize("stability", [4, 30, 365])
def test_miss_needs_a_refresh_on_the_same_day(stability):
    c = completion(last_reviewed=TODAY, stability_days=stability)
    events = [event(success=True, days_ago=9), event(success=False, days_ago=0)]
    assert completion_retrievability(c, TODAY) == 1.0          # the reason for this task
    assert current_recall(c, events, TODAY) == 0.0
    assert classify_memory_state(0.0) == "rusty"

@pytest.mark.parametrize("credit, days_after, still", [
    ("coded", 1, False), ("explained", 1, False),
    ("coded", 0, True),              # same day as the miss
    ("learning", 1, True), ("self_reported", 1, True),
    (None, 1, False),                # event from before v11
])
def test_what_ends_needs_a_refresh(credit, days_after, still): ...

def test_claims_alone_have_no_memory():
    assert current_recall(c, [event(credit="self_reported")], TODAY) is None

def test_next_day_recall_after_a_miss_uses_real_elapsed_time():
    s, peak = update_stability(30, 30, 0.9, success=False)
    r = compute_retrievability(1, s)
    assert update_stability(s, peak, r, success=True)[0] == pytest.approx(19.06, abs=0.01)
```

  Service test: after a miss today, `get_dashboard_summary` counts the problem in `memory_health.rusty`, and `get_pattern_roadmaps` gives it `memory_state == "rusty"`.

- [ ] **Step 2:** Run both files. Expected: FAIL, `current_recall` is not defined.
- [ ] **Step 3:** Implement the functions and use them in the readers. A `None` recall gives `memory_state="unseen"`, and it adds 0 to averages and pattern memory.
- [ ] **Step 4:** Run both files. Expected: PASS.
- [ ] **Step 5:** Commit `fix(memory): show a confirmed miss as needs a refresh`.

---

### Task 4: Record evidence

**Files:**
- Create: `dsa_coach/services/attempts.py`, `tests/attempt_helpers.py`, `tests/services/test_attempt_evidence.py`

**Interfaces:**
- Consumes: Tasks 1 and 2.
- Produces (every function also takes `now: datetime | None = None`):

```python
async def open_practice(db, user_id, quest_id, *, session_id, source, saved_code: str | None = None) -> Attempt
async def session_attempt(db, session: Session) -> Attempt | None
async def record_solution_shown(db, attempt_id, kind, *, code: str | None = None) -> Attempt
async def record_points(db, attempt_id, points: list[str], *, message_id: str, said_at: datetime) -> Attempt
async def record_run(db, attempt_id, code, *, passed: bool, started_at: datetime) -> Attempt
```

- Produces for tests: `Learner(db, quest_id)` in `attempt_helpers.py`, with `show(kind="algorithm")`, `points(*names)`, `run(passed=True, code=SOLUTION)`, `finish(outcome="progressed")`, `review(blind=True)`, `day(n)`, `state(released=True)` and `completion()`. It calls the services with its own clock.

Rules:

- `open_practice` returns the open attempt if one exists. On `IntegrityError` it reads the row again. If `saved_code` is given, the completion is solved and the code is a real implementation, it records `saved_solution` with its digest, once per day and digest.
- `session_attempt`: for a queue or mock slot, get the attempt with `id == item["key"]`, or create it. If the old slot has `activity == "relearning"`, record `walkthrough` now. Without a queue, it returns `open_practice` for `session.current_quest`.
- Independence uses the solutions from **all** attempts of the problem.
- An independent point or pass replaces an assisted one. The opposite never happens. The first independent time is kept.
- `record_run` ignores code that is not changed. It never replaces `draft_code` with code that does not parse.
- Evidence for a finished attempt raises `AttemptConflictError`.

- [ ] **Step 1: Write the failing tests**

```python
async def test_partial_work_survives_a_new_session(db):                     # C4
    first = await open_practice(db, "default", TWO_SUM, session_id="s1", source="fast_track")
    await record_points(db, first.id, ["approach"], message_id="m1", said_at=day(1))
    await record_run(db, first.id, DRAFT, passed=False, started_at=day(1))
    again = await open_practice(db, "default", TWO_SUM, session_id="s2", source="fast_track")
    assert again.id == first.id
    assert list(again.explanation) == ["approach"] and again.draft_code == DRAFT

async def test_running_the_old_saved_solution_proves_nothing(db):           # C6
    await solved_before(db, TWO_SUM)
    a = await open_practice(db, "default", TWO_SUM, session_id="s", source="fast_track", saved_code=SOLUTION)
    a = await record_run(db, a.id, SOLUTION, passed=True, started_at=later(a))
    assert a.passed_at is None and a.draft_code is None

async def test_syntax_error_keeps_the_last_draft(db): ...
async def test_two_tabs_get_the_same_attempt(db): ...        # asyncio.gather of two open_practice calls
async def test_open_review_from_before_the_upgrade(db): ...  # slot without a row -> attempt.id == slot key, created once
async def test_solution_shown_while_tests_run(db): ...       # started_at before the solution -> passed_independent is True
async def test_solution_in_another_session_counts_today(db): ...
```

- [ ] **Step 2:** Run `pytest tests/services/test_attempt_evidence.py -v`. Expected: FAIL.
- [ ] **Step 3:** Implement. Each function reads and writes inside one `db.transaction()`.
- [ ] **Step 4:** Run it again. Expected: PASS.
- [ ] **Step 5:** Commit `feat(attempts): record explanations, runs and shown solutions`.

---

### Task 5: Finish an attempt

**Files:**
- Modify: `dsa_coach/services/attempts.py`, `dsa_coach/services/progress_recorder.py`, `dsa_coach/services/practice.py` (`review`)
- Test: `tests/services/test_finish_attempt.py`

**Interfaces:**
- Produces:

```python
@dataclass
class FinishResult:
    attempt_id: str
    status: str                  # recorded | saved | nothing
    credit: str | None
    state: str
    next_review_date: str | None
    message: str

async def finish_attempt(db, user_id, attempt_id, outcome, *, next_review_in_days: int | None = None, now=None) -> FinishResult
async def record_self_report(db, user_id, quest_id, *, now=None) -> FinishResult
# progress_recorder.py
async def record_result(db, user_id, quest_id, *, credit: str | None, missed: bool, small: bool, was_blind: bool | None, attempt_id: str | None, due_in_days: int | None, now: datetime) -> QuestCompletion
```

Rules:

- `record_result` follows the "Memory and schedule" table. It is the only writer of completions and events.
- `completion.success` becomes 1 after a passing run or a self-report, and it never goes back to 0. A new problem that is only explained or missed gets a row with `success=0`, so it has a review date but does not count as solved.
- `progressed` without credit: `saved` for partial work, `nothing` otherwise. The attempt stays open and **no receipt is stored**, so a later finish still works.
- `shaky` without credit acts as `self_reported`.
- `recorded` results use `once(db, user_id, "finish_attempt", attempt_id, {"outcome": outcome}, write)`. A different second outcome gives `AttemptConflictError`.
- `was_blind` is 1 only for a mock, or a review with `blind_mode` on and the slot not revealed. For `learning` and `self_reported` events it is NULL.
- `review()` keeps its signature. It calls `finish_attempt` and then updates the queue item: `independent`, `assisted`, `miss` or `self_reported`. For `saved` and `nothing`, the item stays `pending`.
- **Rollback guard:** write `hints_used=1` for `learning`, and `assistance_tracked=0` for `self_reported`. The old code then does not show them as Cold Verified.

Messages, exact text:

| Case | Text |
|---|---|
| Independent | `Saved. Next review {date}.` |
| Learning | `You worked through it with a solution. Next, recall it on your own. Next review {date}.` |
| Saved | `Your work is saved. Continue any time from where you stopped.` |
| Nothing | `Nothing to save yet. Explain an idea or run some code first.` |
| Missed | `You found something worth practising. We'll revisit it tomorrow.` |
| Self-reported | `Noted. We'll check it together in 2 days.` |

- [ ] **Step 1: Write the failing tests**, one per row of the memory table, and these:

```python
async def test_partial_finish_changes_nothing_then_completes(learner):      # C4
    await learner.points("approach", "why")
    saved = await learner.finish()
    assert (saved.status, await learner.completion()) == ("saved", None)
    learner.day(3)
    await learner.points("edge_cases", "complexity")
    assert (await learner.finish()).credit == "explained"

async def test_reading_a_solution_keeps_memory(old_learner):                # C2
    before = await old_learner.completion()
    await old_learner.show("code")
    assert (await old_learner.finish()).status == "nothing"
    assert await old_learner.completion() == before

async def test_know_this_moves_only_the_date(old_learner):
    before = await old_learner.completion()
    await old_learner.finish("self_reported")
    after = await old_learner.completion()
    assert replace(after, next_review_in=before.next_review_in) == before
    assert due_date(after) == old_learner.today + timedelta(days=2)

async def test_same_day_passes_grow_memory_once(old_learner): ...
async def test_first_miss_applies_after_a_pass_today(old_learner): ...
async def test_same_finish_twice_writes_once(learner): ...    # one event, equal results
async def test_two_tabs_with_different_outcomes(learner): ... # the second raises AttemptConflictError
async def test_missed_new_problem_is_scheduled_but_not_solved(learner): ...
```

- [ ] **Step 2:** Run `pytest tests/services/test_finish_attempt.py -v`. Expected: FAIL.
- [ ] **Step 3:** Implement. Keep `record_solve` and `record_review_result` until Task 7.
- [ ] **Step 4:** Run it with `tests/api/test_practice.py`. Update that file where it expects a pass without evidence. Expected: PASS.
- [ ] **Step 5:** Commit `feat(attempts): one service decides credit, memory and schedule`.

---

### Task 6: API

**Files:**
- Create: `dsa_coach/api/routes_attempts.py`, `tests/api/test_attempts_api.py`
- Modify: `api/app.py`, `api/schemas.py`, `api/routes_solutions.py` (`run_solution`, `get_solution`), `api/routes_progress.py`, `api/practice.py` (`finish_mock`, `advance`), `api/routes_chat.py`

**Interfaces:**
- Produces:

| Route | Body | Returns |
|---|---|---|
| `POST /api/attempts` | `quest_id`, `session_id`, `source`, `saved_solution_visible: bool = true` | Attempt view |
| `GET /api/attempts/{id}` | | Attempt view |
| `POST /api/attempts/{id}/solution` | | Attempt view, after `walkthrough` is recorded |
| `POST /api/attempts/{id}/finish` | `outcome`: `progressed`, `shaky`, `missed` or `self_reported` | `FinishResult` |
| `POST /api/solutions/{quest_id}/run` | adds optional `attempt_id` | adds `evidence`: `saved`, `ignored` or `none` |

Attempt view: `id`, `kind`, `status`, `has_tests`, `coded`, `solution_shown_today`, `draft_code`, `state`. For a review or mock slot, it has no `quest_id` and no pattern. It has no explanation points until `EXPLAINED_RELEASED` is true.

Rules:

- A pass is proof only if `result.mode == "curated_suite"`, all tests passed, `total_count > 0`, and `scratch` is false. Take `started_at` before the run.
- If the attempt is finished, the code still runs, and `evidence` is `ignored`.
- An attempt of another problem gives `409`. An unknown attempt, or one of another user, gives `404`. Check this before the run.
- `get_solution` for a slot returns `draft_code` as `content` if it exists, else the starter. `has_saved_solution` stays false there.
- `POST /progress/solve` calls `record_self_report`. `POST /progress/review` with a session uses `review()`. Without a session, a success is a self-report and a failure is a confirmed miss.
- `finish_mock`: if the slot attempt has a pass, call `finish_attempt(..., "progressed")` before the debrief. Otherwise change nothing.
- `relearn` and the solution route in a queue record `walkthrough`, set `revealed`, and turn Blind Mode off. Relearning no longer blocks a successful finish.
- Remove the `payload.assistance` call to `mark_help`. Accept the field and ignore it, so an open browser tab still works.

- [ ] **Step 1: Write the failing tests** with the `studio` fixture (move it to `tests/api/conftest.py`):

```python
async def test_click_without_work_never_adds_mastery(studio):
    c, db = studio
    before = (await c.get("patterns")).json()
    r = await c.post("progress/solve", json={"quest_id": NEW_QUEST})
    assert r.status_code == 200
    assert scores((await c.get("patterns")).json()) == scores(before)

async def test_run_after_finish_keeps_the_result(studio): ...      # evidence == "ignored", same row
async def test_blind_attempt_leaks_nothing(studio): ...            # quest_id and pattern not in any response text
async def test_wrong_problem_is_409_and_code_does_not_run(studio, monkeypatch): ...
async def test_mock_with_a_pass_is_coded_and_without_changes_nothing(studio): ...
async def test_script_without_tests_is_not_proof(studio): ...      # a NeetCode problem
async def test_blind_review_draft_returns_after_reload(studio): ...
```

  Use the real pattern route from `routes_dashboard.py` for `patterns`.

- [ ] **Step 2:** Run it. Expected: FAIL with `404`.
- [ ] **Step 3:** Implement. Write evidence under `st.session_lock` when there is a session.
- [ ] **Step 4:** Run `pytest tests/api -v`. Expected: PASS.
- [ ] **Step 5:** Commit `feat(api): attempts, solution disclosure and honest finish`.

---

### Task 7: Coach tools and prompts

**Files:**
- Create: `dsa_coach/tools/evidence.py`, `tests/agent/test_evidence_tools.py`
- Modify: `tools/consolidated.py`, `tools/registry.py` (context keys), `tools/session_quest.py`, `tools/progress_review.py`, `tools/pattern_learning.py`, `agent/workflows.py`, `agent/sdk_agent.py`, `ai/student_context.py`, `services/progress_recorder.py`, `services/practice.py`
- Modify prompts: `core.md`, `guided_practice.md`, `blind_review.md`, `sprint_15m.md` in `dsa_coach/ai/skills/`

**Interfaces:**
- Produces two tools, available in every mode except a mock:
  - `show_solution(kind)`: `kind` is a `Literal` of `SOLUTION_KINDS`. Call it alone, before any solution text.
  - `record_explanation(points)`: a list of `POINTS` that the learner's **current message** shows. (Phase 2 adds older messages.)
- `turn_id` and `turn_started_at` become context keys: in both key lists in `registry.py`, and in the `kwargs` of `sdk_agent`. `run_stream` sets `turn_started_at` when the learner's message arrives, and it is the `said_at` time.

Changes:

- `complete_quest()` and `record_review(quest_id, success, next_review_in_days)` lose `hints_used`. Both call `finish_attempt`. If the result is `saved` or `nothing`, the tool returns the message and tells the coach what is missing. The coach cannot choose credit.
- Outside a queue, the coach cannot record a miss. It tells the learner to use the Miss button.
- `record_learning(type="milestone")` returns an error. Other types do not change.
- Remove `acknowledge_explanation`, its 5-word minimum, `mark_help`, `record_solve` and `record_review_result`.
- In a queue, `manage_solution` that loads a file records `saved_solution`.
- Student context gets one line for the current attempt: accepted points, and "do not ask for these again".
- Prompt text must say: questions, hints and "think about a hashmap" need no tool. Call `show_solution` before a complete algorithm, pseudocode, code or a walkthrough, also when several hints together give the full algorithm. Accept short, dictated and informal answers if the meaning is correct. Never ask the learner to repeat an accepted point. Never tell the learner that asking for help costs credit. Remove every "hints_used" instruction.

- [ ] **Step 1: Write the failing tests** with a mocked model:

```python
async def test_questions_and_hints_leave_full_credit(agent, learner):       # scenarios 1, 2
    for text in ["Can the array be empty?", "Is O(n^2) too slow?", "I need a hint"]:
        await agent.turn(text, reply="Think about what a hashmap lets you look up.")
    await agent.turn(FULL_EXPLANATION, tools=[("record_explanation", {"points": list(POINTS)})])
    assert (await learner.finish()).credit == "explained"

async def test_explanation_then_solution_in_the_same_turn(agent, learner): ...  # scenario 7: independent
async def test_short_dictated_point_is_accepted(agent): ...    # "o of n time o of n space"
async def test_coach_cannot_choose_credit(agent): ...          # record_review(success=True), no evidence -> no event
async def test_coach_cannot_create_a_milestone(agent): ...
async def test_mock_has_no_evidence_tools(agent): ...
def test_prompts_do_not_mention_old_rules(): ...  # no "hints_used", "Cold Verified", "acknowledge_explanation"
```

- [ ] **Step 2:** Run it. Expected: FAIL.
- [ ] **Step 3:** Implement. Move the tests of removed functions to `finish_attempt`. Do not delete a test unless its rule is gone.
- [ ] **Step 4:** Run `pytest tests/agent tests/ai tests/tools -v`. Expected: PASS, except the 3 older tracing failures.
- [ ] **Step 5:** Run `grep -rnE "record_solve|record_review_result|mark_help|acknowledge_explanation" dsa_coach`. Expected: no output.
- [ ] **Step 6:** Commit `feat(coach): record shown solutions and explanations`.

---

### Task 8: One source of truth

**Files:**
- Create: `dsa_coach/services/mastery_service.py`, `tests/services/test_one_source_of_truth.py`
- Modify: `domain/mastery.py`, `services/dashboard_service.py`, `services/attempts.py` (milestone), `api/routes_dashboard.py:117`, `ai/student_context.py:409`, `tools/session_quest.py:86,510`, `tools/pattern_learning.py:49,122`, `tools/quest_helpers.py:180`, `storage/db_progress.py`

**Interfaces:**
- Produces:

```python
@dataclass(frozen=True)
class PatternStanding:
    pattern_id: str
    solved: int
    total: int
    coded: int             # coded, verified or interview_ready
    interview_ready: int   # state is interview_ready and memory is fresh
    score: int             # 0-100
    mastered: bool

async def get_problem_states(db, user_id) -> dict[str, ProblemState]
async def get_pattern_standings(db, user_id, source="fast_track") -> dict[str, PatternStanding]
```

- `mastery_state` in API responses now holds the six learner states.
- `stats` gets `total_solved` (all tracks), `earlier_solves`, `coded_count`, `verified_count` and `interview_ready_count`. It keeps `completed` and `total_problems` for the selected track. It loses `interview_proof_count`, `cold_verified_count`, `assisted_count` and `legacy_count`.

Rules:

- **Solved** means `completion.success`, everywhere. This includes `get_total_quests_completed`, `completed_count`, the pattern `solved` count, and the mock's list of known problems.
- `compute_pattern_mastery` takes `evidence: list[str]` in place of `problem_states`, and `recalls: list[float]` in place of `avg_retrievability`. It uses `EVIDENCE_WEIGHT`, and `sum(recalls) / total_problems` for memory points. `recalls` has each `current_recall` that is not `None`. "Solved" inside it means a weight above 0, so a claim adds nothing.
- Blind recognition and `cold_recall_rate` ignore `learning` and `self_reported` events.
- `mastered` means every problem in the pattern that has tests is Verified, and at least one has tests. `finish_attempt` awards `pattern_mastered` from it. Milestones that already exist stay.
- `quest_helpers`: a prerequisite is met with 2 solved problems, or all if fewer. The new `mastered` is strict, and it would lock the later patterns.
- Nobody reads `pattern_progress.progress` or `.mastered`. The columns stay.

- [ ] **Step 1: Write the failing tests**

```python
async def test_117_style_history_stays_visible(db):                         # C1
    await solved_before(db, *FAST_TRACK_IDS[:3], *NEETCODE_IDS[:2])
    stats = (await get_dashboard_summary(db, source="fast_track"))["stats"]
    assert (stats["total_solved"], stats["completed"], stats["earlier_solves"]) == (5, 3, 5)
    assert stats["coded_count"] == stats["verified_count"] == 0

async def test_every_reader_shows_the_same_state(db): ...
    # one coded problem: roadmap, matrix, due list, get_dashboard tool, list_patterns,
    # pattern details and student context agree on solved count and score

def test_one_verified_problem_of_19_is_5_percent():
    score = compute_pattern_mastery(
        total_problems=19, evidence=["verified"] + ["none"] * 18, recalls=[1.0],
        overdue_count=0, concepts_understood=0, concepts_total=4, recurring_mistakes=0,
    )
    assert score.overall == 5

async def test_miss_keeps_the_state_and_lowers_the_fresh_count(db): ...     # C3
async def test_claim_adds_nothing_even_without_concepts(db): ...
async def test_milestone_needs_every_testable_problem_verified(db): ...   # with release on; none with it off
async def test_later_patterns_stay_unlocked_for_old_solves(db): ...
```

- [ ] **Step 2:** Run it. Expected: FAIL.
- [ ] **Step 3:** Implement. Build `get_pattern_standings` from `get_pattern_roadmaps`, so the score has one calculation.
- [ ] **Step 4:** Run `pytest`. Expected: only the 3 older failures.
- [ ] **Step 5:** Run `grep -rnE "cold_verified|interview_proof|\.mastered|classify_problem_mastery" dsa_coach --include=*.py`. Expected: only the storage of old columns.
- [ ] **Step 6:** Commit `refactor(mastery): one state for dashboard, coach and milestones`.

---

### Task 9: Screens

**Files:**
- Modify: `frontend/src/api/types.ts`, `api/client.ts`, `App.tsx`, `features/coach/CodeDrawer.tsx`, `CoachView.tsx`, `ReviewCheckpoint.tsx`, `features/progress/ProgressView.tsx`, `UpNextTab.tsx`, `PatternsTab.tsx`, `MatrixTab.tsx`, `MasteryBadge.tsx`
- Test: `frontend/e2e/studio.spec.ts`, `appearance.spec.ts`, `real_data_smoke.spec.ts`, new `frontend/e2e/evidence.spec.ts`

What the learner sees:

```text
Your progress
117 problems solved          0 coded on your own          62% estimated recall
91 of 93 in this track

Your 117 earlier solves are kept. Each one moves up when you code it again on your own.  [OK]
```

- **Header:** `total_solved` is the first and largest number. The note uses `earlier_solves`, shows only if it is above 0, and `localStorage` keeps the dismissal.
- **Badge:** To do, Learning, Explained, Coded, Verified, Interview-ready. An earlier solve shows "Learning · solved earlier". A missed problem also shows "Needs a refresh".
- **Practice buttons:** "Finish", "Show me the solution", "I solved it somewhere else". Remove "Mark Solved" and the Hints menu.
- **Review buttons:** "Finish", "Shaky (+2d)", "I know this", "Miss". "Finish" is always enabled, and the server decides. The queue label for `self_reported` is "We'll check it in 2 days".
- "Show me the solution" first calls the solution route, then sends the chat message "Show me the solution."
- Show the `message` from `FinishResult` as it is. Add no scores.
- **No tests:** show "Implement: no tests yet" near Run.
- **Attempts:** the drawer calls `POST /api/attempts` when a practice problem opens. It calls it again with `saved_solution_visible: true` when the learner selects "View Saved", and with `false` on Blank Slate. After Finish, the next run opens a new attempt.
- **Draft:** prefer the `sessionStorage` draft, then `content` from the server.
- Remove the help phrase check, `evidence`, `canPassRecall` and `runPassedForQuest` from `App.tsx`.

- [ ] **Step 1: Write the failing browser tests** in `evidence.spec.ts`: finish with no work shows "Nothing to save yet"; a passing run then Finish shows "Saved." and "Coded"; Miss shows "Needs a refresh" on Progress on the same day; the header shows the total of all tracks when the track menu changes; a blind review never shows the pattern name; a reload in a new tab restores the last run draft in a review.
- [ ] **Step 2:** Run `cd frontend && npm run test:e2e -- evidence.spec.ts`. Expected: FAIL.
- [ ] **Step 3:** Implement. Update `studio.spec.ts:177` from "Mark Solved" to "Finish".
- [ ] **Step 4:** Run `npm run build && npm run test:e2e`. Expected: PASS.
- [ ] **Step 5:** Look at Progress, practice and review at 1280 px and 375 px wide. No text is cut, and each button can be reached.
- [ ] **Step 6:** Commit `feat(ui): show solved history, evidence and memory`.

---

### Task 10: Acceptance, rehearsal and release

**Files:**
- Create: `tests/test_phase1_acceptance.py`, `tests/storage/test_v11_live_copy.py` (marked `integration`, reads `COACH_DB_COPY`)
- Modify: `README.md`, `CLAUDE.md` (schema v11, new modules, state names), the spec (add the changes C1 to C7)

- [ ] **Step 1: Write one test per scenario**, with `Learner` and `released=True`:

| # | Scenario | Expected |
|---|---|---|
| 1 | Several clarifying questions | No effect on credit |
| 2 | Hints, then the learner derives the algorithm | Full credit |
| 3 | Coach shows the algorithm, nothing more (C2) | Exposure stored. State, mastery, memory and dates unchanged. |
| 4 | Pseudocode, then tests pass on the same day | `learning`, review tomorrow |
| 5 | Earlier help, solved alone days later | `coded`, full weight |
| 6 | Explained in one session, coded in another on the same day | `verified` |
| 7 | Understanding shown, then a solution is requested | The explanation stays independent |
| 8 | Miss on an Interview-ready problem (C3) | State stays, memory is Needs a refresh today, and a recall on a later day ends it |
| 10 | Finish with no work | No event, no change |
| C1 | 117 earlier solves | 117 solved, 0 coded, 0 new attempts |
| C4 | Three points, a break, then the fourth | `explained`, and no memory change before the fourth |
| Example | Day 1 solution, day 2 explain, day 4 code, day 10 blind review | `interview_ready` |

- [ ] **Step 2:** Run `make check`. Expected: no new failure against the baseline. The baseline has 2 mypy errors and 3 tracing failures.
- [ ] **Step 3: Rehearse on a copy.** Stop the running app first. Then make a consistent copy outside the repo with `sqlite3 "file:coach.db?mode=ro" ".backup '<scratch>/coach.db'"`, and run `COACH_DB_COPY=<scratch>/coach.db pytest -m integration tests/storage/test_v11_live_copy.py -v`. It asserts: every old row is the same; `total_solved` is the number of solved rows (117 on 2026-12-26); `attempts` is empty; `PRAGMA integrity_check` is `ok`; the open review queue still loads.
- [ ] **Step 4: Rehearse the rollback.** Use that migrated copy, with one `learning`, one `self_reported` and one missed new problem added. In a worktree at `b6edaa7`, start the old app on the copy. Expected: it starts, Progress loads, no added row shows Cold Verified, and one solve can be saved. Then open the copy with the new code again. Expected: no error, and that solve counts as an earlier solve.
- [ ] **Step 5:** Compare pattern percentages on the copy before and after. Expected on the data of 2026-12-26: Arrays & Hashing goes from 66% to 63%, and the other 16 Fast Track patterns do not change. Time alone also lowers memory, so compare both versions on the same day. Explain any other change before you continue.
- [ ] **Step 6:** Update the documents. Commit `docs: describe learning evidence and schema v11`.
- [ ] **Step 7:** Show the user the results of Steps 2 to 5. **Ask before the merge and before the first start on the live database.**

## Rollback

| Problem | Action | Data |
|---|---|---|
| Error during the migration | None. The transaction goes back to v10. The app does not start, and the old code still works. | Nothing is lost |
| Bug after the release | Stop the app. Go back to commit `b6edaa7` or revert the merge. **Do not restore the database.** | v11 only adds, so the old code can read it. The old code counts a missed new problem as solved until the new code returns. |
| Only the Explained label is wrong | Keep `EXPLAINED_RELEASED = False` | Evidence is kept |
| Damaged database | Stop the app. Move `coach.db`, `coach.db-wal` and `coach.db-shm` to another folder. Copy `backups/coach.db.v11_premigrate.*.bak` to `coach.db`. | Work after the upgrade is lost. **Ask the user first.** |

Do not write a down-migration. Deleting `attempts` would delete learning evidence.

## Not in Phase 1

Result cards, the "practise next" sentence, coach-suggested misses, the full recommender, explanation ticks and the accuracy check (Phase 2). Phone access, lost-connection recovery and Continue learning (Phase 3). Spec scenarios 9 and 12 are in Phase 2, and scenario 11 is in Phase 3.
