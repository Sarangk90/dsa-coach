"""A learner with their own clock, for tests of attempts."""

from datetime import date, datetime, timedelta

from dsa_coach.domain.credit import POINTS, ProblemState, problem_state
from dsa_coach.runner import get_problem_spec
from dsa_coach.services import attempts as service
from dsa_coach.services.practice import slot
from dsa_coach.storage.db import Database
from dsa_coach.storage.models import Attempt, QuestCompletion

TWO_SUM = "arrays_hashing_two_sum"
STARTER = get_problem_spec(TWO_SUM).starter_code
SOLUTION = '''def two_sum(nums, target):
    """Find the two indices."""
    seen = {}
    for i, n in enumerate(nums):
        if target - n in seen:
            return [seen[target - n], i]
        seen[n] = i
'''
OTHER_SOLUTION = """def two_sum(nums, target):
    for i in range(len(nums)):
        for j in range(i + 1, len(nums)):
            if nums[i] + nums[j] == target:
                return [i, j]
"""
DRAFT = "def two_sum(nums, target):\n    return [0, 0]\n"


def day(n: int, *, hour: int = 9, minute: int = 0) -> datetime:
    return datetime(2026, 3, 1, hour, minute) + timedelta(days=n - 1)


async def solved_before(db: Database, *quest_ids: str, at: datetime | None = None):
    """Add solves from before v11: a completion and an event without evidence."""
    at = at or day(1) - timedelta(days=30)
    for quest_id in quest_ids:
        pattern = quest_id.removesuffix("_two_sum") if quest_id == TWO_SUM else "p"
        await db.upsert_quest_completion(
            QuestCompletion(
                id="",
                quest_id=quest_id,
                pattern_id=pattern,
                completed_at=at,
                stability_days=30,
                peak_stability_days=30,
            )
        )
        await db.add_practice_event(
            "default", quest_id, pattern, "solve", event_date=at
        )


async def solved_with_help(db: Database, quest_id: str, user_id: str) -> None:
    """Add an assisted solve from three days ago, from before v11."""
    at = datetime.now() - timedelta(days=3)
    pattern = "arrays_hashing"
    await db.upsert_quest_completion(
        QuestCompletion(
            id=f"{user_id}_{quest_id}",
            user_id=user_id,
            quest_id=quest_id,
            pattern_id=pattern,
            completed_at=at,
            hints_used=2,
        )
    )
    await db.add_practice_event(
        user_id, quest_id, pattern, "solve", hints_used=2, event_date=at
    )


async def queue_session(db: Database, quest_id: str = TWO_SUM):
    """Create an active blind review session with one question."""
    session = await db.create_session(session_type="review", current_quest=quest_id)
    return await db.update_session_metadata(
        session.id,
        {
            "review_queue": [slot(quest_id, "Question")],
            "source": "fast_track",
            "blind_mode": True,
            "warmup_state": "active",
        },
    )


async def prove(
    db: Database,
    quest_id: str = TWO_SUM,
    *,
    user_id: str = "default",
    session_id: str | None = None,
    code: str = SOLUTION,
    shown: bool = False,
) -> Attempt:
    """Record a passing run now, in the open attempt of a session or a problem.

    With ``shown``, the learner saw the algorithm first.
    """
    attempt = None
    if session_id and (session := await db.get_session(session_id)):
        attempt = await service.session_attempt(db, session)
    if attempt is None:
        attempt = await service.open_practice(
            db, user_id, quest_id, session_id=None, source="fast_track"
        )
    if shown:
        await service.record_solution_shown(db, attempt.id, "algorithm")
    return await service.record_run(
        db, attempt.id, code, passed=True, started_at=datetime.now()
    )


class Learner:
    """Calls the services like a real learner. Time moves only when asked."""

    def __init__(self, db: Database, quest_id: str = TWO_SUM):
        self.db, self.quest_id = db, quest_id
        self.now = day(1)
        self.attempt: Attempt | None = None

    @property
    def today(self) -> date:
        return self.now.date()

    def day(self, n: int) -> None:
        self.now = day(n)

    def _tick(self) -> datetime:
        self.now += timedelta(minutes=1)
        return self.now

    async def open(self, **kwargs) -> Attempt:
        if self.attempt is None or self.attempt.status == "finished" or kwargs:
            self.attempt = await service.open_practice(
                self.db,
                "default",
                self.quest_id,
                session_id="s",
                source="fast_track",
                now=self._tick(),
                **kwargs,
            )
        return self.attempt

    async def show(self, kind: str = "algorithm", code: str | None = None) -> None:
        attempt = await self.open()
        self.attempt = await service.record_solution_shown(
            self.db, attempt.id, kind, code=code, now=self._tick()
        )

    async def points(self, *names: str) -> None:
        attempt = await self.open()
        self.attempt = await service.record_points(
            self.db,
            attempt.id,
            list(names or POINTS),
            message_id="m",
            said_at=self._tick(),
        )

    async def run(self, passed: bool = True, code: str = SOLUTION) -> None:
        attempt = await self.open()
        self.attempt = await service.record_run(
            self.db, attempt.id, code, passed=passed, started_at=self._tick()
        )

    async def review(self, blind: bool = True, kind: str = "review") -> Attempt:
        """Start a review (or a mock) of the problem in its own session."""
        session = await self.db.create_session(
            session_type=kind, current_quest=self.quest_id
        )
        metadata = {
            "review_queue": [slot(self.quest_id, "Question")],
            "source": "fast_track",
            "blind_mode": blind,
            "warmup_state": "active",
        }
        if kind == "mock":
            metadata["mock_started_at"] = self.now.isoformat()
        updated = await self.db.update_session_metadata(session.id, metadata)
        self.attempt = await service.session_attempt(self.db, updated, now=self._tick())
        return self.attempt

    async def finish(self, outcome: str = "progressed", **kwargs):
        attempt = await self.open()
        result = await service.finish_attempt(
            self.db, "default", attempt.id, outcome, now=self._tick(), **kwargs
        )
        self.attempt = await self.db.get_attempt(attempt.id)
        return result

    async def finish_again(self, outcome: str = "progressed"):
        """Send the finish of the same attempt once more."""
        assert self.attempt is not None
        return await service.finish_attempt(
            self.db, "default", self.attempt.id, outcome, now=self._tick()
        )

    async def events(self):
        events = await self.db.get_practice_events()
        return [e for e in events if e.quest_id == self.quest_id]

    async def completion(self) -> QuestCompletion | None:
        return await self.db.get_quest_completion("default", self.quest_id)

    async def state(self, released: bool = True) -> ProblemState:
        return problem_state(
            await self.db.get_attempts("default", self.quest_id),
            await self.events(),
            await self.completion(),
            explained_released=released,
        )
