"""Attempts over HTTP: evidence, shown solutions and honest finish."""

import json
import os
import time
from datetime import datetime
from typing import Any

import pytest

from dsa_coach.ai.client import LLMResponse, StreamChunk
from dsa_coach.api import routes_solutions
from dsa_coach.domain import credit
from dsa_coach.runner import get_problem_spec
from dsa_coach.services.attempts import record_points
from tests.attempt_helpers import DRAFT, OTHER_SOLUTION, SOLUTION, STARTER, TWO_SUM

NEW_QUEST = "arrays_hashing_top_k_frequent_elements"
NO_TESTS = next(
    q
    for q in (
        "arrays_hashing_contains_duplicate",
        "contains_duplicate",
        "valid_anagram",
    )
    if get_problem_spec(q) is None
)


def scores(patterns: dict) -> dict:
    return {p["pattern_id"]: p["progress"] for p in patterns["patterns"]}


async def _open(c, quest_id=TWO_SUM, **body) -> dict:
    r = await c.post("attempts", json={"quest_id": quest_id, **body})
    assert r.status_code == 200, r.text
    return r.json()


async def _run(c, quest_id, code, **body) -> dict:
    r = await c.post(f"solutions/{quest_id}/run", json={"code": code, **body})
    assert r.status_code == 200, r.text
    return r.json()


async def _finish(c, attempt_id, outcome="progressed"):
    return await c.post(f"attempts/{attempt_id}/finish", json={"outcome": outcome})


async def _review(c, quest_id=TWO_SUM, mode="reviewing") -> tuple[str, str]:
    body = {"mode": mode, "quest_id": quest_id, "blind_mode": True}
    session = (await c.post("sessions", json=body)).json()
    return session["id"], session["current_quest"]


async def test_click_without_work_never_adds_mastery(studio):
    c, db = studio
    before = (await c.get("patterns")).json()
    r = await c.post("progress/solve", json={"quest_id": NEW_QUEST})
    assert r.status_code == 200, r.text
    assert r.json()["credit"] == "self_reported"
    attempt = await _open(c, "arrays_hashing_group_anagrams")
    assert (await _finish(c, attempt["id"])).json()["status"] == "nothing"
    after = scores((await c.get("patterns")).json())
    assert after == scores(before)


async def test_unknown_problem_is_404(studio):
    c, _ = studio
    for path in ("attempts", "progress/solve"):
        r = await c.post(path, json={"quest_id": "not_a_problem_xyz"})
        assert r.status_code == 404


async def test_run_then_finish_then_run_keeps_the_result(studio):
    c, db = studio
    attempt = await _open(c)
    assert (attempt["kind"], attempt["has_tests"], attempt["coded"]) == (
        "practice",
        True,
        False,
    )
    run = await _run(c, TWO_SUM, SOLUTION, attempt_id=attempt["id"])
    assert (run["passed"], run["evidence"]) == (True, "saved")
    done = (await _finish(c, attempt["id"])).json()
    assert (done["status"], done["credit"], done["state"]) == (
        "recorded",
        "coded",
        "coded",
    )
    saved = await db.get_attempt(attempt["id"])
    late = await _run(c, TWO_SUM, OTHER_SOLUTION, attempt_id=attempt["id"])
    assert (late["passed"], late["evidence"]) == (True, "ignored")
    assert await db.get_attempt(attempt["id"]) == saved
    assert (await _finish(c, attempt["id"])).json() == done
    assert (await _finish(c, attempt["id"], "missed")).status_code == 409
    assert (await _open(c))["id"] != attempt["id"]


async def test_runs_that_are_not_work_save_nothing(studio):
    c, db = studio
    attempt = await _open(c)
    for code, extra in ((STARTER, {}), (SOLUTION, {"scratch": True})):
        run = await _run(c, TWO_SUM, code, attempt_id=attempt["id"], **extra)
        assert run["evidence"] == "none"
    assert (await _run(c, TWO_SUM, SOLUTION))["evidence"] == "none"
    assert (await db.get_attempt(attempt["id"])).draft_code is None


async def test_failed_run_is_saved_work(studio):
    c, _ = studio
    attempt = await _open(c)
    run = await _run(c, TWO_SUM, DRAFT, attempt_id=attempt["id"])
    assert (run["passed"], run["evidence"]) == (False, "saved")
    assert (await _finish(c, attempt["id"])).json()["status"] == "saved"
    assert (await c.get(f"attempts/{attempt['id']}")).json()["draft_code"] == DRAFT


async def test_script_without_tests_is_not_proof(studio):
    c, db = studio
    attempt = await _open(c, NO_TESTS, source="neetcode_150")
    assert attempt["has_tests"] is False
    code = "class Solution:\n    def solve(self, nums):\n        return len(nums)\n"
    run = await _run(c, NO_TESTS, code, attempt_id=attempt["id"])
    assert run["evidence"] == "saved"
    assert (await db.get_attempt(attempt["id"])).passed_at is None
    assert (await _finish(c, attempt["id"])).json()["status"] == "saved"


async def test_wrong_problem_is_409_and_code_does_not_run(studio, monkeypatch):
    c, db = studio
    attempt = await _open(c)

    async def never(*args, **kwargs):
        raise AssertionError("The code must not run")

    monkeypatch.setattr(routes_solutions, "run_solution_code", never)
    body = {"code": SOLUTION, "attempt_id": attempt["id"]}
    r = await c.post("solutions/arrays_hashing_group_anagrams/run", json=body)
    assert r.status_code == 409
    r = await c.post(f"solutions/{TWO_SUM}/run", json={**body, "attempt_id": "no"})
    assert r.status_code == 404
    other = (await db.get_attempt(attempt["id"])).model_copy(
        update={"id": "theirs", "user_id": "someone"}
    )
    await db.insert_attempt(other)
    r = await c.post(f"solutions/{TWO_SUM}/run", json={**body, "attempt_id": "theirs"})
    assert r.status_code == 404
    assert (await c.get("attempts/theirs")).status_code == 404
    assert (await _finish(c, "theirs")).status_code == 404
    assert (await c.post("attempts/theirs/solution")).status_code == 404


async def test_a_visible_saved_solution_is_not_proof(studio, tmp_path):
    c, _ = studio
    await c.get(f"solutions/{TWO_SUM}")
    file = next((tmp_path / "solutions").rglob(f"{TWO_SUM}.py"))
    file.write_text(SOLUTION)
    old = time.time() - 40 * 86400
    os.utime(file, (old, old))
    attempt = await _open(c)
    assert attempt["solution_shown_today"] is True
    run = await _run(c, TWO_SUM, SOLUTION, attempt_id=attempt["id"])
    assert (run["passed"], run["evidence"]) == (True, "none")
    # Blank Slate: the same code is now their own work, but not independent today.
    again = await _open(c, saved_solution_visible=False)
    assert (again["id"], again["solution_shown_today"]) == (attempt["id"], True)
    run = await _run(c, TWO_SUM, SOLUTION, attempt_id=attempt["id"])
    assert run["evidence"] == "saved"
    assert (await _finish(c, attempt["id"])).json()["credit"] == "learning"


async def test_solution_button_records_it(studio):
    c, _ = studio
    attempt = await _open(c)
    assert attempt["solution_shown_today"] is False
    shown = (await c.post(f"attempts/{attempt['id']}/solution")).json()
    assert shown["solution_shown_today"] is True
    await _run(c, TWO_SUM, SOLUTION, attempt_id=attempt["id"])
    done = (await _finish(c, attempt["id"])).json()
    assert (done["credit"], done["state"]) == ("learning", "learning")


# ==================== Reviews and mocks ====================


async def test_blind_attempt_leaks_nothing(studio):
    c, _ = studio
    sid, key = await _review(c)
    texts = []

    async def call(method, path, **kwargs):
        r = await c.request(method, path, **kwargs)
        assert r.is_success, r.text
        texts.append(r.text)

    body = {"quest_id": key, "session_id": sid}
    await call("POST", "attempts", json=body)
    await call("GET", f"attempts/{key}")
    run = {"code": SOLUTION, "session_id": sid, "attempt_id": key}
    await call("POST", f"solutions/{key}/run", json=run)
    await call("GET", f"solutions/{key}", params={"session_id": sid})
    await call("POST", f"attempts/{key}/finish", json={"outcome": "progressed"})
    await call("GET", f"attempts/{key}")
    for text in texts:
        assert TWO_SUM not in text
        assert "arrays_hashing" not in text and "Arrays" not in text
        assert "explanation" not in text


async def test_review_finish_moves_the_queue(studio):
    c, db = studio
    sid, key = await _review(c)
    attempt = await _open(c, key, session_id=sid)
    assert (attempt["id"], attempt["kind"]) == (key, "review")
    assert (await _finish(c, key)).json()["status"] == "nothing"
    await _run(c, key, SOLUTION, session_id=sid, attempt_id=key)
    assert (await _finish(c, key)).json()["credit"] == "coded"
    meta = (await c.get(f"sessions/{sid}")).json()["metadata"]
    assert meta["review_queue"][0]["status"] == "independent"
    assert meta["warmup_state"] == "done"
    [event] = await db.get_practice_events("default")
    assert (event.was_blind, event.credit) == (True, "coded")


async def test_question_outside_the_session_is_409(studio):
    c, _ = studio
    sid, _key = await _review(c)
    body = {"quest_id": "design_lru_cache", "session_id": sid}
    assert (await c.post("attempts", json=body)).status_code == 409


@pytest.mark.parametrize("route", ["solution", "relearn"])
async def test_solution_in_a_review_ends_blind_mode_not_the_review(studio, route):
    c, db = studio
    sid, key = await _review(c)
    await _open(c, key, session_id=sid)
    if route == "solution":
        r = await c.post(f"attempts/{key}/solution")
    else:
        action = {"action": "relearn", "key": key}
        r = await c.post(f"sessions/{sid}/warmup", json=action)
    assert r.status_code == 200, r.text
    session = await db.get_session(sid)
    assert session.metadata["blind_mode"] is False
    assert session.metadata["review_queue"][0]["revealed"] is True
    [shown] = (await db.get_attempt(key)).solutions_shown
    assert shown["kind"] == "walkthrough"
    await _run(c, key, SOLUTION, session_id=sid, attempt_id=key)
    assert (await _finish(c, key)).json()["credit"] == "learning"
    [event] = await db.get_practice_events("default")
    assert event.was_blind is None


async def test_work_before_the_solution_keeps_its_credit(studio):  # scenario 7
    c, _ = studio
    sid, key = await _review(c)
    await _open(c, key, session_id=sid)
    await _run(c, key, SOLUTION, session_id=sid, attempt_id=key)
    await c.post(f"attempts/{key}/solution")
    assert (await _finish(c, key)).json()["credit"] == "coded"


async def test_blind_review_draft_returns_after_reload(studio):
    c, _ = studio
    sid, key = await _review(c)
    await _open(c, key, session_id=sid)
    await _run(c, key, DRAFT, session_id=sid, attempt_id=key)
    r = (await c.get(f"solutions/{key}", params={"session_id": sid})).json()
    assert (r["content"], r["starter_code"]) == (DRAFT, STARTER)
    assert r["has_saved_solution"] is False


async def test_mock_with_a_pass_is_coded_and_without_changes_nothing(studio):
    c, db = studio
    for passes in (False, True):
        sid, key = await _review(c, mode="simulating")
        attempt = await _open(c, key, session_id=sid)
        assert attempt["kind"] == "mock"
        assert (await c.post(f"attempts/{key}/solution")).status_code == 409
        assert (await _finish(c, key)).status_code == 409
        if passes:
            saved = await db.get_attempt(key)
            await db.update_attempt(
                saved.model_copy(
                    update={
                        "draft_code": DRAFT,
                        "passed_at": saved.started_at,
                        "passed_independent": True,
                    }
                )
            )
        for _ in range(2):
            r = await c.post(f"sessions/{sid}/mock/finish", json={})
            assert r.status_code == 200, r.text
        events = await db.get_practice_events("default")
        assert [(e.credit, e.was_blind) for e in events] == (
            [("coded", True)] if passes else []
        )
        assert (await db.get_attempt(key)).status == ("finished" if passes else "open")


async def test_a_run_after_the_mock_ends_is_ignored(studio):
    c, db = studio
    sid, key = await _review(c, mode="simulating")
    await _open(c, key, session_id=sid)
    await c.post(f"sessions/{sid}/mock/finish", json={})
    code = "def anything(*args):\n    return 1\n"
    run = await _run(c, key, code, session_id=sid, attempt_id=key)
    assert run["evidence"] == "ignored"
    assert (await db.get_attempt(key)).draft_code is None


async def test_old_help_flag_costs_nothing(studio, monkeypatch):
    from dsa_coach.ai.client import LLMResponse, StreamChunk

    async def stream(**kwargs):
        yield StreamChunk(type="text_delta", text="What does a map look up?")
        yield StreamChunk(
            type="response_complete", response=LLMResponse(content="What?")
        )

    monkeypatch.setattr("dsa_coach.ai.client.stream_ai_response_with_tools", stream)
    c, _ = studio
    sid, key = await _review(c)
    await _open(c, key, session_id=sid)
    body = {"message": "I need a hint", "assistance": True, "attempt_key": key}
    assert "event: error" not in (await c.post(f"sessions/{sid}/chat", json=body)).text
    meta = (await c.get(f"sessions/{sid}")).json()["metadata"]
    assert meta["review_queue"][0]["hints"] == 0
    await _run(c, key, SOLUTION, session_id=sid, attempt_id=key)
    assert (await _finish(c, key)).json()["credit"] == "coded"


async def test_a_timed_out_run_keeps_the_last_good_draft(studio):
    c, _ = studio
    attempt = await _open(c)
    await _run(c, TWO_SUM, DRAFT, attempt_id=attempt["id"])
    loop = "def two_sum(nums, target):\n    while True:\n        pass\n"
    assert (await _run(c, TWO_SUM, loop, attempt_id=attempt["id"]))["timed_out"]
    assert (await c.get(f"attempts/{attempt['id']}")).json()["draft_code"] == DRAFT


async def test_own_code_after_a_solution_survives_a_reload(studio):
    c, _ = studio  # solved earlier, without a saved file
    attempt = await _open(c)
    await c.post(f"attempts/{attempt['id']}/solution")
    etag = (await c.get(f"solutions/{TWO_SUM}")).json()["etag"]
    body = {"content": SOLUTION, "etag": etag}
    saved = await c.put(f"solutions/{TWO_SUM}", json=body, headers={"If-Match": etag})
    assert saved.status_code == 200, saved.text
    assert (await _open(c))["id"] == attempt["id"]
    run = await _run(c, TWO_SUM, SOLUTION, attempt_id=attempt["id"])
    assert (run["passed"], run["evidence"]) == (True, "saved")
    assert (await _finish(c, attempt["id"])).json()["credit"] == "learning"


# ==================== The card and the ticks ====================


async def _current(c, session_id) -> Any:
    r = await c.get("attempts/current", params={"session_id": session_id})
    assert r.status_code == 200, r.text
    return r.json()


async def test_current_attempt_only_reads(studio):
    c, db = studio
    body = {"mode": "practicing", "quest_id": TWO_SUM}
    sid = (await c.post("sessions", json=body)).json()["id"]
    assert await _current(c, sid) is None
    assert await db.get_attempts("default", TWO_SUM) == []
    attempt = await _open(c, session_id=sid)
    assert (await _current(c, sid))["id"] == attempt["id"]
    await _run(c, TWO_SUM, SOLUTION, attempt_id=attempt["id"])
    await _finish(c, attempt["id"])
    assert await _current(c, sid) is None
    r = await c.get("attempts/current", params={"session_id": "no"})
    assert r.status_code == 404


async def test_points_follow_the_released_label(studio, monkeypatch):
    c, db = studio
    body = {"mode": "practicing", "quest_id": TWO_SUM}
    sid = (await c.post("sessions", json=body)).json()["id"]
    attempt = await _open(c, session_id=sid)
    said = {"message_id": "m1", "said_at": datetime.now()}
    await record_points(db, attempt["id"], ["why", "approach"], **said)
    monkeypatch.setattr(credit, "EXPLAINED_RELEASED", False)
    assert (await _current(c, sid))["points"] == []
    monkeypatch.setattr(credit, "EXPLAINED_RELEASED", True)
    assert (await _current(c, sid))["points"] == ["approach", "why"]


async def test_a_mock_shows_no_points(studio, monkeypatch):
    c, db = studio
    monkeypatch.setattr(credit, "EXPLAINED_RELEASED", True)
    body = {"mode": "simulating", "launch": "mock", "blind_mode": True}
    session = (await c.post("sessions", json=body)).json()
    sid, key = session["id"], session["current_quest"]
    await _open(c, key, session_id=sid)
    said = {"message_id": "m1", "said_at": datetime.now()}
    await record_points(db, key, ["approach"], **said)
    assert (await _current(c, sid))["points"] == []


async def test_current_attempt_in_a_blind_review_leaks_nothing(studio):
    c, _ = studio
    sid, key = await _review(c)
    await _open(c, key, session_id=sid)
    r = await c.get("attempts/current", params={"session_id": sid})
    assert r.json()["id"] == key
    assert TWO_SUM not in r.text and "arrays" not in r.text.lower()


async def test_mark_as_missed_in_chat_shows_the_card(studio, monkeypatch):
    c, _ = studio

    async def stream(**kwargs):
        yield StreamChunk(type="response_complete", response=LLMResponse(content="Ok"))

    monkeypatch.setattr("dsa_coach.ai.client.stream_ai_response_with_tools", stream)
    sid, key = await _review(c)
    r = await c.post(f"sessions/{sid}/chat", json={"message": "Mark as missed"})
    [rep] = [
        data["rep_logged"]
        for line in r.text.splitlines()
        if line.startswith("data: ")
        and "rep_logged" in (data := json.loads(line[len("data: ") :]))
    ]
    assert rep["card"]["headline"] == "You found something worth practising."
    assert rep["quest_id"] == key
    assert TWO_SUM not in r.text
