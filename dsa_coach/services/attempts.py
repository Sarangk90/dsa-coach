"""Open attempts and record what the learner explained and coded.

Evidence is saved when it happens, not at the end. ``domain.credit`` holds the
rules; every function here reads and writes inside one transaction.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, replace
from datetime import date, datetime
from uuid import uuid4

from ..curriculum import (
    get_pattern_name,
    get_problem_name,
    load_all_problems,
    resolve_canonical_quest_id,
)
from ..domain import credit as rules
from ..domain.credit import (
    INDEPENDENT_CREDITS,
    POINTS,
    SOLUTION_KINDS,
    accept_points,
    accept_run,
    as_of,
    attempt_credit,
    code_digest,
    has_implementation,
    has_partial_work,
    is_changed_code,
    is_earlier_solve,
    is_independent,
    known_points,
    problem_state,
)
from ..domain.memory_decay import completion_retrievability, human_memory_summary
from ..domain.readiness import review_due_date
from ..domain.result_card import build_card
from ..runner import get_problem_spec
from ..storage.db import Database
from ..storage.models import Attempt, Message, QuestCompletion, Session
from .mastery_service import get_problem_states, is_mastered
from .practice import AttemptConflictError, current, once
from .progress_recorder import CLAIM_REVIEW_DAYS, record_result

OUTCOMES = ("progressed", "shaky", "missed", "self_reported")
SHAKY_REVIEW_DAYS = 2
WELCOME_BACK_DAYS = 7


@dataclass
class FinishResult:
    """What the learner sees after Finish. ``message`` is shown as it is."""

    attempt_id: str
    status: str  # recorded | saved | nothing
    credit: str | None
    state: str
    next_review_date: str | None
    message: str
    memory_summary: str = ""
    # Built on each read. It is not in the receipt, so older code can read that.
    card: dict | None = None


def receipt(result: FinishResult) -> dict:
    """Return the part of a result that is stored for a repeated Finish."""
    return {k: v for k, v in asdict(result).items() if k != "card"}


def _shown_at(entry: dict) -> datetime:
    return datetime.fromisoformat(entry["at"])


async def shown_solutions(db: Database, attempt: Attempt) -> list[datetime]:
    """Return every time a solution of this problem was shown, in any session."""
    attempts = await db.get_attempts(attempt.user_id, attempt.quest_id)
    return [_shown_at(s) for a in attempts for s in a.solutions_shown]


async def _get_attempt(db: Database, attempt_id: str) -> Attempt:
    attempt = await db.get_attempt(attempt_id)
    if attempt is None:
        raise LookupError("Unknown attempt")
    return attempt


async def _open_attempt(db: Database, attempt_id: str) -> Attempt:
    attempt = await _get_attempt(db, attempt_id)
    if attempt.status != "open":
        raise AttemptConflictError("This attempt has ended.")
    return attempt


def _with_solution(
    attempt: Attempt, kind: str, digest: str | None, now: datetime
) -> Attempt:
    shown = {"kind": kind, "at": now.isoformat(), "digest": digest}
    return attempt.model_copy(
        update={"solutions_shown": [*attempt.solutions_shown, shown]}
    )


async def _shows_a_solution(
    db: Database, attempt: Attempt, saved_at: datetime | None, now: datetime
) -> bool:
    """True if the saved file in the editor is a solution, not today's own work.

    The time of the last change decides. A file from today is work of today. An
    older file is a solution if help came before it on the day it was written,
    or if it was there before this attempt and the problem was solved.
    """
    if saved_at is not None:
        if saved_at.date() == now.date():
            return False
        if not is_independent(saved_at, await shown_solutions(db, attempt)):
            return True
        if saved_at > attempt.started_at:
            return False
    user_id, quest_id = attempt.user_id, attempt.quest_id
    if any(a.passed_at for a in await db.get_attempts(user_id, quest_id)):
        return True
    events = await db.get_practice_events(user_id)
    return is_earlier_solve(
        [e for e in events if e.quest_id == quest_id],
        await db.get_quest_completion(user_id, quest_id),
    )


async def open_practice(
    db: Database,
    user_id: str,
    quest_id: str,
    *,
    session_id: str | None,
    source: str,
    saved_code: str | None = None,
    saved_at: datetime | None = None,
    blank: bool = False,
    now: datetime | None = None,
) -> Attempt:
    """Open or continue the practice attempt of a problem.

    ``saved_code`` is the solution file that the learner sees now, last changed
    at ``saved_at``. ``blank``
    means they chose an empty editor: what they write next is their own work,
    also if it is equal to the saved solution. The exposure stays recorded.
    """
    now = now or datetime.now()
    quest_id = resolve_canonical_quest_id(quest_id)
    async with db.transaction():
        attempt = await db.get_open_practice(user_id, quest_id)
        if attempt is None:
            attempt = Attempt(
                id=str(uuid4()),
                user_id=user_id,
                session_id=session_id,
                quest_id=quest_id,
                source=source,
                kind="practice",
                started_at=now,
            )
            await db.insert_attempt(attempt)
        if blank:
            return await _forget_shown_code(db, attempt)
        if saved_code and has_implementation(saved_code):
            digest = code_digest(saved_code)
            known_today = any(
                s["digest"] == digest and _shown_at(s).date() == now.date()
                for s in attempt.solutions_shown
            )
            if not known_today and await _shows_a_solution(db, attempt, saved_at, now):
                attempt = _with_solution(attempt, "saved_solution", digest, now)
                await db.update_attempt(attempt)
        return attempt


async def _forget_shown_code(db: Database, attempt: Attempt) -> Attempt:
    """Clear the digests of a problem, but keep the times of exposure."""
    for a in await db.get_attempts(attempt.user_id, attempt.quest_id):
        if any(s["digest"] for s in a.solutions_shown):
            shown = [{**s, "digest": None} for s in a.solutions_shown]
            a = a.model_copy(update={"solutions_shown": shown})
            await db.update_attempt(a)
        if a.id == attempt.id:
            attempt = a
    return attempt


async def session_attempt(
    db: Database, session: Session, *, now: datetime | None = None
) -> Attempt | None:
    """Return the attempt behind a session's current question."""
    now = now or datetime.now()
    meta = session.metadata
    if not meta.get("review_queue"):
        if not session.current_quest:
            return None
        return await open_practice(
            db,
            session.user_id,
            session.current_quest,
            session_id=session.id,
            source=meta.get("source") or "fast_track",
            now=now,
        )
    item = current(session)
    if item is None:
        return None
    async with db.transaction():
        if known := await db.get_attempt(item["key"]):
            return known
        # A question from before v11 that already has its result needs no attempt.
        if item["status"] != "pending" or meta.get("mock_finished_at"):
            return None
        attempt = Attempt(
            id=item["key"],
            user_id=session.user_id,
            session_id=session.id,
            quest_id=item["quest_id"],
            source=meta.get("source") or "fast_track",
            kind="mock" if meta.get("mock_started_at") else "review",
            started_at=now,
        )
        if item.get("activity") == "relearning":
            attempt = _with_solution(attempt, "walkthrough", None, now)
        await db.insert_attempt(attempt)
        return attempt


async def peek_attempt(db: Database, session: Session) -> Attempt | None:
    """Return the open attempt of the current question. Never create one."""
    if not session.current_quest:
        return None
    item = current(session)
    attempt = (
        await db.get_attempt(item["key"])
        if item
        else await db.get_open_practice(
            session.user_id, resolve_canonical_quest_id(session.current_quest)
        )
    )
    return attempt if attempt and attempt.status == "open" else None


async def shown_points(db: Database, attempt: Attempt) -> list[str]:
    """Return the accepted points for the screen. Empty until the label is released."""
    if not rules.EXPLAINED_RELEASED or attempt.kind == "mock":
        return []
    attempts = await db.get_attempts(attempt.user_id, attempt.quest_id)
    known = known_points(attempt, [a for a in attempts if a.id != attempt.id])
    return [p for p in rules.POINTS if p in known]


def _question_key(session: Session) -> str | None:
    if item := current(session):
        return item["key"]
    quest_id = session.current_quest
    return resolve_canonical_quest_id(quest_id) if quest_id else None


def is_about_another_question(session: Session, turn_id: str | None) -> bool:
    """Say if the learner sent this message while another question was open.

    A message without a question can open one: "Let's do Two Sum, I'd use a map".
    """
    turn = session.metadata.get("practice_turns", {}).get(turn_id or "")
    return bool(turn) and turn.get("key") != _question_key(session)


async def answer_message(
    db: Database, session: Session, messages_ago: int
) -> Message | None:
    """Return an earlier learner message, if it is about the current question.

    A message is bound to its question when it is sent. Time alone is not
    enough: the learner can go to another problem and come back.
    """
    if not session.current_quest:
        return None
    item = current(session)
    quest_id = resolve_canonical_quest_id(session.current_quest)
    key = _question_key(session)
    turns = session.metadata.get("practice_turns", {})

    def bound(message: Message) -> bool:
        return turns.get(message.turn_id, {}).get("key") == key

    messages = [
        m for m in reversed(await db.get_messages(session.id)) if m.role == "user"
    ]
    if item:
        # In a review, the coach sees only the messages of this question.
        messages = [m for m in messages if bound(m)]
    if messages_ago >= len(messages) or not bound(messages[messages_ago]):
        return None
    message = messages[messages_ago]
    ended = [
        a.finished_at
        for a in await db.get_attempts(session.user_id, quest_id)
        if a.finished_at
    ]
    return message if all(message.created_at > at for at in ended) else None


async def record_solution_shown(
    db: Database,
    attempt_id: str,
    kind: str,
    *,
    code: str | None = None,
    now: datetime | None = None,
) -> Attempt:
    """Record that a solution was shown. It earns nothing and costs nothing."""
    if kind not in SOLUTION_KINDS:
        raise ValueError(f"Unknown solution kind: {kind}")
    async with db.transaction():
        attempt = await _get_attempt(db, attempt_id)
        digest = code_digest(code) if code else None
        attempt = _with_solution(attempt, kind, digest, now or datetime.now())
        await db.update_attempt(attempt)
        return attempt


async def record_points(
    db: Database,
    attempt_id: str,
    points: list[str],
    *,
    message_id: str,
    said_at: datetime,
) -> Attempt:
    """Record explanation points that the learner showed at ``said_at``."""
    if unknown := set(points) - set(POINTS):
        raise ValueError(f"Unknown point: {', '.join(sorted(unknown))}")
    async with db.transaction():
        attempt = await _open_attempt(db, attempt_id)
        attempt = accept_points(
            attempt,
            points,
            message_id=message_id,
            at=said_at,
            independent=is_independent(said_at, await shown_solutions(db, attempt)),
        )
        await db.update_attempt(attempt)
        return attempt


def _shown_digests(attempt: Attempt, attempts: list[Attempt], at: datetime) -> set[str]:
    """Return the shown code that proves nothing when it runs unchanged.

    It blocks only this attempt and this day. In a later review, the same code
    from memory is a real recall.
    """
    return {
        s["digest"]
        for a in attempts
        for s in a.solutions_shown
        if s["digest"] and (a.id == attempt.id or _shown_at(s).date() == at.date())
    }


async def record_run(
    db: Database,
    attempt_id: str,
    code: str,
    *,
    passed: bool,
    started_at: datetime,
) -> Attempt:
    """Record a run of the learner's own code. Other code changes nothing."""
    async with db.transaction():
        attempt = await _open_attempt(db, attempt_id)
        spec = get_problem_spec(attempt.quest_id)
        attempts = await db.get_attempts(attempt.user_id, attempt.quest_id)
        shown = _shown_digests(attempt, attempts, started_at)
        if not is_changed_code(code, spec.starter_code if spec else None, shown):
            return attempt
        independent = is_independent(
            started_at, [_shown_at(s) for a in attempts for s in a.solutions_shown]
        )
        attempt = accept_run(
            attempt, code, passed=passed, at=started_at, independent=independent
        )
        if passed and not independent:
            # The same code tomorrow is still today's helped solution.
            attempt = _with_solution(attempt, "code", code_digest(code), started_at)
        await db.update_attempt(attempt)
        return attempt


# ==================== Finish ====================


async def learner_state(db: Database, user_id: str, quest_id: str) -> str:
    events = await db.get_practice_events(user_id)
    return problem_state(
        await db.get_attempts(user_id, quest_id),
        [e for e in events if e.quest_id == quest_id],
        await db.get_quest_completion(user_id, quest_id),
    ).state


async def finished_today(
    db: Database, attempt: Attempt, *, now: datetime | None = None
) -> Attempt | None:
    """Return today's finished practice, if ``attempt`` is still empty.

    The editor opens the next attempt right after Finish.
    """
    today = (now or datetime.now()).date()
    if attempt.kind != "practice" or has_partial_work(attempt):
        return None
    done = [
        a
        for a in await db.get_attempts(attempt.user_id, attempt.quest_id)
        if a.kind == "practice" and a.finished_at and a.finished_at.date() == today
    ]
    return max(done, key=lambda a: a.finished_at or a.started_at, default=None)


def _proved_at(attempt: Attempt, credit: str | None, now: datetime) -> datetime:
    """Return when the learner showed what ``credit`` rewards.

    Finish can come days later. Memory and dates count from the proof.
    """
    if credit not in (*INDEPENDENT_CREDITS, "learning"):
        return now
    times = []
    if attempt.passed_at and credit != "explained":
        times.append(attempt.passed_at)
    if credit in ("explained", "both") or not times:
        times += [datetime.fromisoformat(p["at"]) for p in attempt.explanation.values()]
    return max(times)


def _message(credit: str | None, due: date, today: date) -> str:
    days = (due - today).days
    if days <= 0 and credit in INDEPENDENT_CREDITS:
        return "Saved. This problem is ready for a review now."
    if credit == "self_reported":
        if days == CLAIM_REVIEW_DAYS:
            return "Noted. We'll check it together in 2 days."
        return f"Noted. Next review {due}."
    if credit is None:
        if days == 1:
            return "You found something worth practising. We'll revisit it tomorrow."
        return f"You found something worth practising. Next review {due}."
    if credit == "learning":
        return (
            "You worked through it with a solution. Next, recall it on your own. "
            f"Next review {due}."
        )
    return f"Saved. Next review {due}."


def _summary(credit: str | None, completion: QuestCompletion, today: date) -> str:
    if credit is None:
        return "Needs another review"
    if credit == "self_reported":
        return "Not checked yet"
    return human_memory_summary(
        completion_retrievability(completion, today), completion.stability_days
    )


async def _recorded(
    db: Database,
    attempt_id: str,
    credit: str | None,
    completion: QuestCompletion,
    now: datetime,
) -> FinishResult:
    due = review_due_date(
        completion.completed_at, completion.last_reviewed, completion.next_review_in
    )
    return FinishResult(
        attempt_id=attempt_id,
        status="recorded",
        credit=credit,
        state=await learner_state(db, completion.user_id, completion.quest_id),
        next_review_date=due.isoformat(),
        message=_message(credit, due, now.date()),
        memory_summary=_summary(credit, completion, now.date()),
    )


async def _award_mastery(db: Database, user_id: str, pattern_id: str) -> None:
    """Add the milestone of a mastered pattern. Later calls change nothing."""
    ids = [
        p["problem_id"]
        for p in load_all_problems(None)
        if p["pattern_id"] == pattern_id
    ]
    if is_mastered(ids, await get_problem_states(db, user_id)):
        await db.add_milestone(
            user_id,
            "pattern_mastered",
            f"Mastered {get_pattern_name(pattern_id)}",
            pattern_id=pattern_id,
        )


async def _question(db: Database, attempt: Attempt) -> tuple[dict, dict]:
    """Return the session metadata and the queue item behind an attempt."""
    session = await db.get_session(attempt.session_id) if attempt.session_id else None
    meta = session.metadata if session else {}
    queue = meta.get("review_queue", [])
    return meta, next((i for i in queue if i["key"] == attempt.id), {})


async def _with_card(
    db: Database,
    attempt: Attempt,
    attempts: list[Attempt],
    result: FinishResult,
    now: datetime,
) -> FinishResult:
    """Add the card. Only older results count, so a repeat gives the same card."""
    at = attempt.finished_at or now
    others = [as_of(a, at) for a in attempts if a.id != attempt.id]
    results = sorted(
        (
            e
            for e in await db.get_practice_events(attempt.user_id)
            if e.attempt_id != attempt.id and e.event_date <= at
        ),
        key=lambda e: e.event_date,
    )
    events = [e for e in results if e.quest_id == attempt.quest_id]

    alone = [e.event_date.date() for e in events if e.credit in INDEPENDENT_CREDITS]
    helped = [
        _shown_at(s).date()
        for a in (*others, attempt)
        for s in a.solutions_shown
        if s["kind"] != "saved_solution"
    ]
    proved = _proved_at(attempt, result.credit, at).date()
    used_solution_before = result.credit in INDEPENDENT_CREDITS and any(
        day < proved and (not alone or day > max(alone)) for day in helped
    )
    quiet_days = (at.date() - results[-1].event_date.date()).days if results else 0

    due = result.next_review_date
    card = build_card(
        title=get_problem_name(attempt.quest_id),
        attempt=attempt,
        points=known_points(attempt, others),
        status=result.status,
        credit=result.credit,
        missed=result.status == "recorded" and result.credit is None,
        state_before=problem_state(others, events, None).state,
        state=result.state,
        has_tests=get_problem_spec(attempt.quest_id) is not None,
        due=date.fromisoformat(due) if due else None,
        today=at.date(),
        used_solution_before=used_solution_before,
        back_after_break=quiet_days >= WELCOME_BACK_DAYS,
        released=rules.EXPLAINED_RELEASED,
    )
    return replace(result, card=asdict(card) if card else None)


async def finish_attempt(
    db: Database,
    user_id: str,
    attempt_id: str,
    outcome: str,
    *,
    next_review_in_days: int | None = None,
    now: datetime | None = None,
) -> FinishResult:
    """Finish an attempt. The evidence decides the credit, not the caller.

    Without a full proof, "progressed" only saves the work: the attempt stays
    open and nothing else changes.
    """
    if outcome not in OUTCOMES:
        raise ValueError(f"Unknown outcome: {outcome}")
    now = now or datetime.now()
    async with db.transaction():
        attempt = await _get_attempt(db, attempt_id)
        if attempt.user_id != user_id:
            raise LookupError("Unknown attempt")
        quest_id = attempt.quest_id
        attempts = await db.get_attempts(user_id, quest_id)
        credit = attempt_credit(attempt, [a for a in attempts if a.id != attempt.id])
        missed = outcome == "missed"
        if missed:
            credit = None
        elif credit is None and outcome != "progressed":
            credit = "self_reported"
        if credit is None and not missed and attempt.status == "open":
            partial = has_partial_work(attempt)
            if done := await finished_today(db, attempt, now=now):
                # The editor opened this attempt after Finish. Show that result.
                return await finish_attempt(
                    db, user_id, done.id, done.outcome or "progressed", now=now
                )
            if partial:
                message = (
                    "Your work is saved. Continue any time from where you stopped."
                )
            elif _shown_digests(attempt, attempts, now):
                message = (
                    "Nothing new to save yet. This is your saved solution. "
                    "Use Blank Slate to show it on your own."
                )
            else:
                message = "Nothing to save yet. Explain an idea or run some code first."
            result = FinishResult(
                attempt_id=attempt.id,
                status="saved" if partial else "nothing",
                credit=None,
                state=await learner_state(db, user_id, quest_id),
                next_review_date=None,
                message=message,
            )
            return await _with_card(db, attempt, attempts, result, now)

        async def write() -> dict:
            await _open_attempt(db, attempt.id)
            meta, item = await _question(db, attempt)
            blind = None
            if attempt.kind != "practice":
                blind = attempt.kind == "mock" or bool(
                    meta.get("blind_mode") and not item.get("revealed")
                )
            shaky = outcome == "shaky"
            at = _proved_at(attempt, credit, now)
            due = SHAKY_REVIEW_DAYS if shaky else None
            if next_review_in_days is not None:
                due = next_review_in_days
            if due is not None:  # the learner counts from today, not from the proof
                due += (now.date() - at.date()).days
            completion = await record_result(
                db,
                user_id,
                quest_id,
                credit=credit,
                missed=missed,
                small=shaky or credit == "learning",
                was_blind=blind if missed or credit in INDEPENDENT_CREDITS else None,
                attempt_id=attempt.id,
                due_in_days=due,
                now=at,
                passed=attempt.passed_at is not None,
                recognition_recorded=bool(item.get("recognized")),
            )
            await db.update_attempt(
                attempt.model_copy(
                    update={
                        "status": "finished",
                        "outcome": outcome,
                        "was_blind": bool(blind),
                        "finished_at": now,
                    }
                )
            )
            await _award_mastery(db, user_id, completion.pattern_id)
            return receipt(await _recorded(db, attempt.id, credit, completion, now))

        fields = {"outcome": outcome}
        saved = await once(db, user_id, "finish_attempt", attempt.id, fields, write)
        return await _with_card(db, attempt, attempts, FinishResult(**saved), now)


async def _record_without_attempt(
    db: Database, user_id: str, quest_id: str, *, missed: bool, now: datetime | None
) -> FinishResult:
    now = now or datetime.now()
    quest_id = resolve_canonical_quest_id(quest_id)
    credit = None if missed else "self_reported"
    async with db.transaction():
        completion = await record_result(
            db,
            user_id,
            quest_id,
            credit=credit,
            missed=missed,
            small=False,
            was_blind=None,
            attempt_id=None,
            due_in_days=None,
            now=now,
        )
        return await _recorded(db, "", credit, completion, now)


async def record_self_report(
    db: Database, user_id: str, quest_id: str, *, now: datetime | None = None
) -> FinishResult:
    """Record "I solved it somewhere else". It plans a review and proves nothing."""
    return await _record_without_attempt(db, user_id, quest_id, missed=False, now=now)


async def record_miss(
    db: Database, user_id: str, quest_id: str, *, now: datetime | None = None
) -> FinishResult:
    """Record a miss that the learner confirmed outside a review session."""
    return await _record_without_attempt(db, user_id, quest_id, missed=True, now=now)
