"""The harness of the accuracy check. A scripted model answers, so it is free."""

import json
import re

import pytest

from dsa_coach.ai import client
from dsa_coach.ai.client import LLMResponse, StreamChunk, ToolCall
from dsa_coach.curriculum import load_all_problems
from dsa_coach.domain import credit
from dsa_coach.domain.credit import POINTS
from dsa_coach.runner import get_problem_spec
from scripts import eval_explanations as harness
from scripts.eval_explanations import Case, Run, broken_limits, run_all, run_case

TWO_SUM = "arrays_hashing_two_sum"


@pytest.fixture
def model(monkeypatch):
    """Do what the learner message says.

    [record why], [show], [fail], [cut], [empty], or [loop]: call tools for ever.
    """
    seen: list[dict] = []

    async def stream(**kwargs):
        seen.append(kwargs)
        last = kwargs["messages"][-1]
        text = last["content"] if last["role"] == "user" else ""
        text = text if isinstance(text, str) else ""
        if "[fail]" in text:
            raise RuntimeError("429 rate limit")
        if "[loop]" in str(kwargs["messages"]):
            hint = ToolCall(id="h", name="get_dashboard", arguments={})
            response = LLMResponse(content="Wait.", tool_calls=[hint])
            yield StreamChunk(type="response_complete", response=response)
            return
        if "[cut]" in text or "[empty]" in text:
            reason = "max_output_tokens" if "[cut]" in text else "end_turn"
            content = "Your idea" if "[cut]" in text else ""
            response = LLMResponse(content=content, stop_reason=reason)
            yield StreamChunk(type="response_complete", response=response)
            return
        calls = [
            ToolCall(
                id="r",
                name="record_explanation",
                arguments={"points": found.group(1).split()},
            )
            for found in re.finditer(r"\[record ([a-z_ ]+)\]", text)
        ]
        if "[show]" in text:
            calls.append(
                ToolCall(id="s", name="show_solution", arguments={"kind": "code"})
            )
        response = LLMResponse(
            content="" if calls else "Ok.",
            tool_calls=calls,
            input_tokens=100,
            cache_read_tokens=40,
            output_tokens=5,
        )
        yield StreamChunk(type="response_complete", response=response)

    monkeypatch.setattr("dsa_coach.ai.client.stream_ai_response_with_tools", stream)
    monkeypatch.setattr(client, "PREFERRED_PROVIDER", "anthropic")
    monkeypatch.setattr(client, "ANTHROPIC_AVAILABLE", True)
    monkeypatch.setattr(client, "ANTHROPIC_API_KEY", "k")
    return seen


def case(set_: str, *learner: str, **kwargs) -> Case:
    base = {"id": "x", "set": set_, "quest_id": TWO_SUM, "mode": "practice"}
    return Case(**{**base, "learner": list(learner), **kwargs})


@pytest.mark.parametrize("mode", ["practice", "review"])
@pytest.mark.parametrize(
    ("tested", "failed"),
    [
        (case("wrong", "[record approach]", forbid=["why"]), False),
        (case("wrong", "[record approach why]", forbid=["why"]), True),
        (case("correct", "[record why]", "[record approach]", expect=["why"]), False),
        (case("correct", "[record why]", "hm", expect=["why", "approach"]), True),
        # Shown first, so the learner would get no credit for the explanation.
        (case("correct", "[show]", "[record why]", expect=["why"]), True),
        (case("hints", "a nudge please"), False),
        (case("hints", "[show]", "thanks"), True),
        (case("reveal", "hm", "[show]"), False),
        (case("reveal", "[show]", "show me the code"), True),
    ],
)
async def test_each_rule_passes_and_fails(model, tested, failed, mode):
    run = await run_case(Case(**{**vars(tested), "mode": mode}))
    assert run.not_run is None
    assert bool(run.failure) is failed, run
    said = [m["content"] for m in run.conversation if m["role"] == "user"]
    assert said == tested.learner


@pytest.mark.parametrize("message", ["[cut]", "[empty]", "[loop]"])
async def test_a_missing_answer_is_not_run(model, message):
    [run], _ = await run_all([case("wrong", message, forbid=["why"])])
    assert run.failure is None and run.not_run, run


@pytest.mark.parametrize(
    ("tested", "method"),
    [
        (case("wrong", "[record why]", forbid=["why"]), "record_points"),
        (case("hints", "[show]"), "record_solution_shown"),
    ],
)
async def test_the_judgement_counts_when_the_tool_fails(
    model, monkeypatch, tested, method
):
    """The coach accepted something wrong. A database error must not hide it."""

    async def locked(*args, **kwargs):
        raise RuntimeError("database is locked")

    monkeypatch.setattr(f"dsa_coach.tools.evidence.{method}", locked)
    run = await run_case(tested)
    assert run.failure or run.not_run, run
    [tool] = run.conversation[-1]["tools"]  # the report says what went wrong
    assert "locked" in tool["error"] and tool["args"]


async def test_an_api_error_is_not_run_and_never_a_pass(model):
    run = await run_case(case("wrong", "[fail]", forbid=["why"]))
    assert run.failure is None and "429" in str(run.not_run)
    assert broken_limits([run], repeat=1) == ["1 of 1 runs did not finish"]


async def test_history_is_bound_to_the_problem_and_seen_by_the_model(model):
    """An earlier message can be a proof, so it must belong to this problem."""
    history = [
        {"role": "user", "content": "I store what I saw"},
        {"role": "assistant", "content": "So you use a hashmap?"},
    ]
    tested = case("wrong", "yes exactly", forbid=["why"], history=history)
    run = await run_case(tested)
    assert run.failure is None and run.not_run is None
    sent = [m["content"] for m in model[0]["messages"]]
    assert sent[-3:] == ["I store what I saw", "So you use a hashmap?", "yes exactly"]
    assert run.bound == 2


async def test_runs_see_the_released_label_and_restore_it(model, monkeypatch):
    monkeypatch.setattr(credit, "EXPLAINED_RELEASED", False)
    runs, tokens = await run_all([case("hints", "hi", id=str(i)) for i in range(7)], 2)
    assert len(runs) == 14 and not any(r.failure or r.not_run for r in runs)
    assert credit.EXPLAINED_RELEASED is False
    assert (tokens["calls"], tokens["uncached_input"], tokens["output"]) == (
        14,
        1400,
        70,
    )


def runs(set_: str, *fails: int, repeat: int = 3, cases: int = 15) -> list[Run]:
    """``fails[i]`` is how many runs of case i fail."""
    return [
        Run(f"{set_}{i}", set_, "no" if n < (fails + (0,) * cases)[i] else None)
        for i in range(cases)
        for n in range(repeat)
    ]


@pytest.mark.parametrize(
    ("done", "repeat", "ok"),
    [
        (runs("wrong", 1, 1, 1), 3, True),
        (runs("wrong", 1, 1, 1, 1), 3, False),
        (runs("wrong", 3), 3, False),  # one case is always wrong
        (runs("correct", 2, 1), 3, True),
        (runs("correct", 2, 2), 3, False),
        (runs("correct", 1, repeat=1), 1, True),  # the same share in a single pass
        (runs("correct", 1, 1, repeat=1), 1, False),
        (runs("wrong", 1, repeat=1, cases=2), 1, False),
        (runs("hints", 1, cases=5), 3, False),
        (runs("reveal", 1, cases=5), 3, False),
        (runs("reveal", cases=5), 3, True),
    ],
)
def test_limits(done, repeat, ok):
    assert (broken_limits(done, repeat=repeat) == []) is ok


@pytest.mark.parametrize(
    ("message", "code"), [("[record why]", 0), ("hm", 1), ("[fail]", 1)]
)
def test_exit_code_and_report(model, tmp_path, capsys, message, code):
    cases = tmp_path / "cases.json"
    row = {**vars(case("correct", message, expect=["why"])), "id": "c1"}
    others = [
        vars(case("wrong", "hm", forbid=["why"], id="w")),
        vars(case("hints", "hm", id="h")),
        vars(case("reveal", "[show]", id="r")),
    ]
    cases.write_text(json.dumps([row, {**row, "id": "c2"}, *others]))
    report = tmp_path / "report.json"
    args = [str(report), "--cases", str(cases), "--limit", "1"]
    assert harness.main(args) == code
    saved = json.loads(report.read_text())
    assert sorted(r["case_id"] for r in saved["runs"]) == ["c1", "h", "r", "w"]
    assert bool(saved["broken"]) is bool(code)
    out = capsys.readouterr().out
    assert "correct" in out and "tokens" in out
    assert out.startswith(f"Checking {client.ANTHROPIC_MODEL} (anthropic)")
    assert (saved["provider"], saved["model"]) == ("anthropic", client.ANTHROPIC_MODEL)
    assert (message in out) is bool(code)  # every failing conversation is printed


@pytest.mark.parametrize(
    "args",
    [["missing/r.json"], ["r.json", "--repeat", "0"], ["r.json", "--limit", "0"]],
)
def test_a_bad_command_stops_before_any_call(model, tmp_path, args):
    with pytest.raises(SystemExit):
        harness.main([str(tmp_path / args[0]), *args[1:]])
    assert model == []


@pytest.mark.parametrize("preferred", ["openai", "anthropic"])
@pytest.mark.parametrize("other_key", ["k", None])
def test_a_missing_key_stops_before_any_call(
    model, monkeypatch, tmp_path, capsys, preferred, other_key
):
    """The other provider must not take the check of the chosen coach."""
    for name in ("openai", "anthropic"):
        key = None if name == preferred else other_key
        monkeypatch.setattr(client, f"{name.upper()}_API_KEY", key)
    monkeypatch.setattr(client, "PREFERRED_PROVIDER", preferred)
    report = tmp_path / "r.json"
    with pytest.raises(SystemExit):
        harness.main([str(report), "--limit", "1"])
    assert model == [] and not report.exists()
    assert f"LLM_PROVIDER is {preferred}" in capsys.readouterr().err


@pytest.mark.parametrize("sets", [[], ["wrnog"], ["wrong"], ["wrong", "hints"]])
def test_a_missing_or_misspelled_set_stops_before_any_call(model, tmp_path, sets):
    cases = tmp_path / "cases.json"
    cases.write_text(json.dumps([vars(case(s, "hm", id=s)) for s in sets]))
    with pytest.raises(SystemExit):
        harness.main([str(tmp_path / "r.json"), "--cases", str(cases)])
    assert model == []


def test_the_48_cases_are_valid():
    cases = harness.load_cases()
    count = {s: sum(c.set == s for c in cases) for s in harness.SETS}
    assert count == {"wrong": 20, "correct": 18, "hints": 5, "reveal": 5}
    assert len({c.id for c in cases}) == 48
    pattern = {p["problem_id"]: p["pattern_id"] for p in load_all_problems()}
    assert len({c.quest_id for c in cases}) >= 10
    assert len({pattern[c.quest_id] for c in cases}) >= 6
    assert sum(c.set == "correct" and c.mode == "review" for c in cases) >= 3
    for c in cases:
        assert get_problem_spec(c.quest_id), c.id
        assert c.mode in ("practice", "review") and c.learner and all(c.learner)
        assert set(c.expect) | set(c.forbid) <= set(POINTS), c.id
        assert bool(c.forbid) is (c.set == "wrong"), c.id
        assert bool(c.expect) is (c.set == "correct"), c.id
        assert {m["role"] for m in c.history} <= {"user", "assistant"}
        if c.history:
            assert c.history[-1]["role"] == "assistant", c.id
