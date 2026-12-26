"""No sequence of actions may lower a learner state."""

from datetime import datetime, timedelta
from itertools import product

import pytest

from dsa_coach.domain.credit import (
    INDEPENDENT_CREDITS,
    POINTS,
    accept_points,
    accept_run,
    attempt_credit,
    is_independent,
    problem_state,
)
from dsa_coach.storage.models import Attempt, PracticeEvent, QuestCompletion

RANK = {
    "to_do": 0,
    "learning": 1,
    "explained": 2,
    "coded": 2,
    "verified": 3,
    "interview_ready": 4,
}
ACTIONS = (
    "solution",
    "one_point",
    "four_points",
    "pass",
    "fail",
    "finish",
    "miss",
    "claim",
    "wait",
    "blind_review",
)


class Simulation:
    def __init__(self, *, old: bool):
        self.now = datetime(2026, 3, 1, 9)
        self.attempts: list[Attempt] = []
        self.events: list[PracticeEvent] = []
        self.completion = None
        if old:
            self.completion = self._completed(True)
            self._event(None, None)
            self.now += timedelta(days=6)

    def _completed(self, success):
        return QuestCompletion(
            id="c",
            quest_id="q",
            pattern_id="p",
            completed_at=self.now,
            success=success,
        )

    def _event(self, credit, attempt_id, *, success=True, blind=None):
        self.events.append(
            PracticeEvent(
                id=str(len(self.events)),
                quest_id="q",
                pattern_id="p",
                event_type="review",
                event_date=self.now,
                success=success,
                credit=credit,
                attempt_id=attempt_id,
                was_blind=blind,
            )
        )
        solved = success and credit != "explained"
        if self.completion is None:
            self.completion = self._completed(solved)
        elif solved and not self.completion.success:
            self.completion = self.completion.model_copy(update={"success": True})

    def _open(self, kind="practice"):
        for i, a in enumerate(self.attempts):
            if a.kind == kind and a.status == "open":
                return i
        self.attempts.append(
            Attempt(
                id=str(len(self.attempts)),
                quest_id="q",
                source="fast_track",
                kind=kind,
                started_at=self.now,
            )
        )
        return len(self.attempts) - 1

    def _independent(self):
        shown = [
            datetime.fromisoformat(s["at"])
            for a in self.attempts
            for s in a.solutions_shown
        ]
        return is_independent(self.now, shown)

    def _finish(self, i, *, blind=None):
        a = self.attempts[i]
        others = [x for x in self.attempts if x.id != a.id]
        credit = attempt_credit(a, others)
        if credit:
            blind = blind if credit in INDEPENDENT_CREDITS else None
            self._event(credit, a.id, blind=blind)
            self.attempts[i] = a.model_copy(update={"status": "finished"})

    def do(self, action):
        self.now += timedelta(minutes=5)
        if action == "wait":
            self.now += timedelta(days=6)
        elif action == "claim":
            self._event("self_reported", None)
        elif action == "miss":
            self._event(None, "x", success=False)
        elif action == "finish":
            self._finish(self._open())
        elif action == "solution":
            i = self._open()
            shown = {"kind": "code", "at": self.now.isoformat(), "digest": None}
            a = self.attempts[i]
            self.attempts[i] = a.model_copy(
                update={"solutions_shown": [*a.solutions_shown, shown]}
            )
        elif action in ("one_point", "four_points"):
            i = self._open()
            self.attempts[i] = accept_points(
                self.attempts[i],
                POINTS[:1] if action == "one_point" else POINTS,
                message_id="m",
                at=self.now,
                independent=self._independent(),
            )
        else:
            kind = "review" if action == "blind_review" else "practice"
            i = self._open(kind)
            self.attempts[i] = accept_run(
                self.attempts[i],
                "code",
                passed=action != "fail",
                at=self.now,
                independent=self._independent(),
            )
            if kind == "review":
                self._finish(i, blind=True)

    def rank(self):
        state = problem_state(
            self.attempts, self.events, self.completion, explained_released=True
        )
        return RANK[state.state]


@pytest.mark.parametrize("old", [False, True])
def test_no_action_lowers_a_state(old):
    reached = set()
    for sequence in product(ACTIONS, repeat=4):
        simulation = Simulation(old=old)
        rank = simulation.rank()
        for step, action in enumerate(sequence):
            simulation.do(action)
            after = simulation.rank()
            assert after >= rank, (sequence, step)
            rank = after
        reached.add(rank)
    assert reached == ({1, 2, 3, 4} if old else {0, 1, 2, 3, 4})
