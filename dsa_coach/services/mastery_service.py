"""The state of every problem. All readers of mastery start here."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping

from ..domain.credit import TO_DO, ProblemState, problem_state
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


def is_mastered(quest_ids: Iterable[str], states: Mapping[str, ProblemState]) -> bool:
    """True if every problem with tests is Verified, and at least one has tests."""
    testable = [q for q in quest_ids if get_problem_spec(q)]
    return bool(testable) and all(
        states.get(q, TO_DO).state in ("verified", "interview_ready") for q in testable
    )
