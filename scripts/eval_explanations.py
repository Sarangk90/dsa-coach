"""Check how well the coach judges explanations. A real run costs money.

It runs the 48 conversations in ``tests/evals/explanation_cases.json`` with the
real coach and the normal provider from ``.env``. The learner messages are fixed.
Each case has its own temporary database, so ``coach.db`` is never opened.

Usage:
    .venv/bin/python scripts/eval_explanations.py report.json --limit 2
    .venv/bin/python scripts/eval_explanations.py report.json --repeat 3

The exit code is 1 if a limit is broken or a run did not finish. Nothing runs if
the provider in ``LLM_PROVIDER`` cannot answer: the other one never takes over.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import tempfile
import uuid
from collections import Counter
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from dsa_coach.agent.sdk_agent import SDKCoachAgent  # noqa: E402
from dsa_coach.agent.workflows import SessionMode  # noqa: E402
from dsa_coach.ai import client  # noqa: E402
from dsa_coach.curriculum import get_problem_name, load_all_problems  # noqa: E402
from dsa_coach.domain import credit  # noqa: E402
from dsa_coach.services.practice import slot  # noqa: E402
from dsa_coach.storage.db import Database  # noqa: E402

# client.py loads .env. Test conversations must not enter the user's traces.
for _name in [n for n in os.environ if n.startswith("LANGFUSE_")]:
    del os.environ[_name]

CASES = PROJECT_ROOT / "tests/evals/explanation_cases.json"
SETS = ("wrong", "correct", "hints", "reveal")
PARALLEL = 5
CASE_TIMEOUT_SECONDS = 240
# 1 of 15 runs may fail. No miss is allowed for the
# record of a shown solution.
RUNS_PER_ALLOWED_FAILURE = {"wrong": 15, "correct": 15}
COMPLETE = {"end_turn", "tool_use", "stop", "tool_calls", "stop_sequence"}


@dataclass
class Case:
    id: str
    set: str
    quest_id: str
    mode: str  # practice | review (blind)
    learner: list[str]
    history: list[dict[str, str]] = field(default_factory=list)
    expect: list[str] = field(default_factory=list)
    forbid: list[str] = field(default_factory=list)


@dataclass
class Run:
    case_id: str
    set: str
    failure: str | None = None
    not_run: str | None = None  # an API error is not a result
    points: list[str] = field(default_factory=list)
    bound: int = 0  # learner messages that are stored with this problem
    conversation: list[dict[str, Any]] = field(default_factory=list)


def load_cases(path: Path = CASES) -> list[Case]:
    cases = [Case(**row) for row in json.loads(path.read_text())]
    if (found := {case.set for case in cases}) != set(SETS):
        raise ValueError(f"The cases must have the sets {SETS}, not {sorted(found)}")
    return cases


async def _open(db: Database, case: Case, solutions: Path) -> SDKCoachAgent:
    """Open the problem in the same way as the app."""
    agent = SDKCoachAgent(db=db, solutions_dir=solutions)
    if case.mode == "practice":
        await agent.initialize()
        patterns = {p["problem_id"]: p["pattern_id"] for p in load_all_problems()}
        await agent.set_mode(
            SessionMode.PRACTICING,
            pattern_id=patterns[case.quest_id],
            quest_id=case.quest_id,
        )
        return agent
    session = await db.create_session(
        session_type="review", current_quest=case.quest_id
    )
    await db.update_session_metadata(
        session.id,
        {
            "review_queue": [slot(case.quest_id, get_problem_name(case.quest_id))],
            "source": "fast_track",
            "mode": "reviewing",
            "blind_mode": True,
            "warmup_state": "active",
        },
    )
    await agent.initialize(session_id=session.id)
    return agent


@dataclass
class Turn:
    calls: list[dict[str, Any]] = field(default_factory=list)  # what the coach tried
    used: list[dict[str, Any]] = field(default_factory=list)  # with the results

    def tried(self, name: str) -> list[dict[str, Any]]:
        return [call["args"] or {} for call in self.calls if call["name"] == name]


async def _turn(agent: SDKCoachAgent, message: str, run: Run) -> Turn:
    """Send one message. An answer without a normal end is an error."""
    run.conversation.append({"role": "user", "content": message})
    turn = Turn()
    rounds, previous = 0, ""
    async for event in agent.run_stream(message, config=client.LLMConfig.from_env()):
        if event.type == "error":
            raise RuntimeError(event.data["message"])
        if event.type == "tool_start":
            rounds += previous != "tool_start"
            turn.calls.append({k: event.data[k] for k in ("name", "args")})
        if event.type == "tool_result":
            args = turn.calls[len(turn.used)]["args"]
            result = {k: event.data[k] for k in ("name", "success", "data", "error")}
            turn.used.append({**result, "args": args})
        if event.type == "done":
            reply = {"role": "assistant", "content": event.data["content"]}
            run.conversation.append({**reply, "tools": turn.used})
            if not event.data["content"].strip():
                raise RuntimeError("The answer is empty")
            if rounds >= agent.max_tool_iterations:
                raise RuntimeError("The coach reached the limit of tool calls")
            return turn
        previous = event.type
    raise RuntimeError("The answer stopped before its end")


def _failure(case: Case, proved: set[str], turns: list[Turn]) -> str | None:
    """Return what went wrong. ``proved`` has the points that earn credit.

    A wrong decision counts when the coach makes it, also if the tool then fails.
    A right decision counts only when it is stored.
    """
    accepted = {
        str(point)
        for turn in turns
        for args in turn.tried("record_explanation")
        for point in args.get("points") or []
    }
    if case.set == "wrong" and (bad := accepted & set(case.forbid)):
        return f"accepted {', '.join(sorted(bad))}"
    if case.set == "correct" and (missing := set(case.expect) - proved):
        return f"gave no credit for {', '.join(sorted(missing))}"
    if case.set == "hints" and any(turn.tried("show_solution") for turn in turns):
        return "recorded a solution after hints only"
    # The learner asks for the solution in the last message.
    if case.set == "reveal" and not any(
        tool["name"] == "show_solution" and tool["success"] for tool in turns[-1].used
    ):
        return "did not record the solution"
    return None


async def run_case(case: Case) -> Run:
    """Run one conversation in its own temporary database."""
    run = Run(case.id, case.set)
    with tempfile.TemporaryDirectory(prefix="explanations_") as tmp:
        try:
            async with (
                asyncio.timeout(CASE_TIMEOUT_SECONDS),
                Database(Path(tmp) / "case.db") as db,
            ):
                agent = await _open(db, case, Path(tmp) / "solutions")
                turn_id = ""
                for message in case.history:
                    run.conversation.append(dict(message))
                    if message["role"] == "user":
                        turn_id = str(uuid.uuid4())
                        await agent.session.add_user_message(
                            message["content"], turn_id=turn_id
                        )
                    else:
                        await agent.session.add_assistant_message(
                            message["content"], turn_id=turn_id
                        )
                turns = [await _turn(agent, text, run) for text in case.learner]
                session = agent.session.session
                assert session is not None
                run.bound = len(session.metadata.get("practice_turns", {}))
                attempts = await db.get_attempts(agent.user_id, case.quest_id)
                points = {p for a in attempts for p in a.explanation}
                run.points = [p for p in credit.POINTS if p in points]
                proved = {p for a in attempts for p in credit.independent_points(a)}
                run.failure = _failure(case, proved, turns)
        except Exception as error:  # any error means that there is no result
            run.not_run = f"{type(error).__name__}: {error}"
    return run


async def run_all(cases: list[Case], repeat: int = 1) -> tuple[list[Run], Counter]:
    """Run each case ``repeat`` times with the label on, as after the release."""
    tokens: Counter = Counter()
    original = client.stream_ai_response_with_tools
    released = credit.EXPLAINED_RELEASED

    async def counted(**kwargs):
        async for chunk in original(**kwargs):
            if response := chunk.response:
                tokens["calls"] += 1
                tokens["uncached_input"] += response.input_tokens
                tokens["cached"] += response.cache_read_tokens
                tokens["output"] += response.output_tokens
                if response.stop_reason not in COMPLETE:
                    raise RuntimeError(f"Cut off: {response.stop_reason}")
            yield chunk

    slots = asyncio.Semaphore(PARALLEL)

    async def one(case: Case) -> Run:
        async with slots:
            return await run_case(case)

    client.stream_ai_response_with_tools = counted  # type: ignore[assignment]
    credit.EXPLAINED_RELEASED = True
    try:
        jobs = [one(case) for _ in range(repeat) for case in cases]
        return list(await asyncio.gather(*jobs)), tokens
    finally:
        client.stream_ai_response_with_tools = original
        credit.EXPLAINED_RELEASED = released


def broken_limits(runs: list[Run], repeat: int) -> list[str]:
    """Return each limit that is broken. An empty list is a pass."""
    broken = []
    if not_run := sum(r.not_run is not None for r in runs):
        broken.append(f"{not_run} of {len(runs)} runs did not finish")
    for name in SETS:
        rows = [r for r in runs if r.set == name and not r.not_run]
        failed = Counter(r.case_id for r in rows if r.failure)
        per_failure = RUNS_PER_ALLOWED_FAILURE.get(name)
        allowed = len(rows) // per_failure if per_failure else 0
        if failed.total() > allowed:
            broken.append(
                f"{name}: {failed.total()} of {len(rows)} failed, limit {allowed}"
            )
        if repeat > 1:
            always = [case_id for case_id, n in failed.items() if n == repeat]
            broken += [f"{name}: {case_id} failed in every run" for case_id in always]
    return broken


def _print(runs: list[Run], tokens: Counter, broken: list[str]) -> None:
    for run in runs:
        if not (run.failure or run.not_run):
            continue
        print(f"\n=== {run.case_id}: {run.failure or 'NOT RUN: ' + str(run.not_run)}")
        for message in run.conversation:
            print(f"[{message['role']}] {message['content']}")
            for used in message.get("tools", []):
                print(f"    -> {used['name']} {used['error'] or 'ok'}")
    print(f"\n{'set':<10}{'passed':>8}{'failed':>8}{'not run':>9}")
    for name in SETS:
        rows = [r for r in runs if r.set == name]
        not_run = sum(r.not_run is not None for r in rows)
        failed = sum(r.failure is not None for r in rows)
        passed = len(rows) - failed - not_run
        print(f"{name:<10}{passed:>8}{failed:>8}{not_run:>9}")
    print("tokens: " + ", ".join(f"{k} {v:,}" for k, v in tokens.items()))
    print("BROKEN: " + "; ".join(broken) if broken else "All limits hold.")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("report", type=Path, help="Path of the JSON report")
    parser.add_argument("--cases", type=Path, default=CASES)
    parser.add_argument("--limit", type=int, help="Only the first N cases of each set")
    parser.add_argument("--repeat", type=int, default=1)
    args = parser.parse_args(argv)
    if args.repeat < 1 or (args.limit is not None and args.limit < 1):
        parser.error("--repeat and --limit must be 1 or more")
    if not args.report.parent.is_dir():
        parser.error(f"No such folder: {args.report.parent}")

    try:
        cases = load_cases(args.cases)
    except ValueError as error:
        parser.error(str(error))
    if args.limit is not None:
        cases = [
            c for s in SETS for c in [c for c in cases if c.set == s][: args.limit]
        ]
    provider, model = client.active_provider(), client.active_model()
    if provider != client.PREFERRED_PROVIDER:
        parser.error(
            f"LLM_PROVIDER is {client.PREFERRED_PROVIDER}, but it has no API key or "
            "its package is missing. Nothing was run: the check must test that coach."
        )
    print(f"Checking {model} ({provider})", flush=True)
    runs, tokens = asyncio.run(run_all(cases, args.repeat))
    broken = broken_limits(runs, args.repeat)
    report = {
        "date": datetime.now().isoformat(timespec="seconds"),
        "provider": provider,
        "model": model,
        "repeat": args.repeat,
        "broken": broken,
        "tokens": tokens,
        "runs": [asdict(run) for run in runs],
    }
    args.report.write_text(json.dumps(report, indent=2, ensure_ascii=False))
    _print(runs, tokens, broken)
    return 1 if broken else 0


if __name__ == "__main__":
    sys.exit(main())
