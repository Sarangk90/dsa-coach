"""The state of every problem. All readers of mastery start here."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping

from ..domain.credit import (
    TO_DO,
    ProblemState,
    as_of,
    independent_points,
    problem_state,
)
from ..domain.practice_focus import PracticeResult
from ..runner import get_problem_spec
from ..storage.db import Database
from ..storage.models import Attempt, PracticeEvent


async def get_problem_states(db: Database, user_id: str) -> dict[str, ProblemState]:
    """Return the state of each problem that the learner has touched."""
    attempts: dict[str, list[Attempt]] = defaultdict(list)
    for attempt in await db.get_attempts(user_id):
        attempts[attempt.quest_id].append(attempt)
    events: dict[str, list[PracticeEvent]] = defaultdict(list)
    for event in await db.get_practice_events(user_id):
        events[event.quest_id].append(event)
    completions = {c.quest_id: c for c in await db.get_completed_quests(user_id)}
    return {
        q: problem_state(attempts.get(q, []), events.get(q, []), completions.get(q))
        for q in attempts.keys() | events.keys() | completions.keys()
    }


def practice_results(attempts: Iterable[Attempt]) -> dict[str, list[PracticeResult]]:
    """Return per problem what was known at the end of each attempt.

    An attempt counts if it has an explanation point or if it was a miss. A pass
    with code only says nothing about the explanation.
    """
    by_quest: dict[str, list[Attempt]] = defaultdict(list)
    for attempt in attempts:
        by_quest[attempt.quest_id].append(attempt)
    results: dict[str, list[PracticeResult]] = defaultdict(list)
    for quest_id, rows in by_quest.items():
        for attempt in rows:
            at = attempt.finished_at
            if at is None or attempt.outcome == "self_reported":
                continue
            if not attempt.explanation and attempt.outcome != "missed":
                continue
            known = set(attempt.explanation)
            if attempt.kind == "practice":
                # A point that was explained before is not missing. A review or a
                # mock tests recall, so it starts from zero.
                for other in rows:
                    known |= independent_points(as_of(other, at))
            results[quest_id].append(PracticeResult(at=at, known=frozenset(known)))
    return results


def is_mastered(quest_ids: Iterable[str], states: Mapping[str, ProblemState]) -> bool:
    """True if every problem with tests is Verified, and at least one has tests."""
    testable = [q for q in quest_ids if get_problem_spec(q)]
    return bool(testable) and all(
        states.get(q, TO_DO).state in ("verified", "interview_ready") for q in testable
    )
