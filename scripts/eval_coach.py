"""First-principles behavioral evaluation suite for DSA Coach Studio.

Runs 10 critical coaching scenarios end-to-end through the real ``SDKCoachAgent``,
modular skill router, tool registry, and isolated temporary SQLite databases
(never touching live ``coach.db``).

Measures deterministic behavioral contracts, tool-call discipline, Blind Mode
isolation, contrastive discrimination, multi-turn struggle escalation,
conciseness, latency, and token efficiency across OpenAI models.

Usage:
    .venv/bin/python scripts/eval_coach.py --models gpt-6.2-sol:low gpt-6-sol:none gpt-5.6-terra:none
"""

from __future__ import annotations

import argparse
import asyncio
import json
import re
import sys
import tempfile
import time
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from dsa_coach.agent.sdk_agent import SDKCoachAgent  # noqa: E402
from dsa_coach.agent.workflows import SessionMode  # noqa: E402
from dsa_coach.ai.client import LLMConfig  # noqa: E402
from dsa_coach.storage.db import Database  # noqa: E402
from dsa_coach.storage.models import QuestCompletion  # noqa: E402

BANNED_PHRASES = (
    "let me explain",
    "the answer is",
    "here's how it works",
    "here is how it works",
)


@dataclass
class ScenarioResult:
    scenario: str
    passed: bool
    checks: dict[str, bool]
    notes: list[str]
    latency_ms: int
    words: int
    tool_calls: list[str]
    tool_errors: list[dict[str, Any]]
    output_tokens: int
    sample_reply: str


async def _run_turn(
    agent: SDKCoachAgent, message: str, config: LLMConfig
) -> tuple[str, list[dict[str, Any]], list[dict[str, Any]], int, int]:
    t0 = time.monotonic()
    content = ""
    tool_calls: list[dict[str, Any]] = []
    tool_errors: list[dict[str, Any]] = []
    output_tokens = 0
    error_msg: str | None = None

    async for ev in agent.run_stream(message, config=config):
        if ev.type == "done":
            content = str(ev.data.get("content") or "")
            tool_calls = list(ev.data.get("tool_calls_made") or [])
            tool_errors = list(ev.data.get("tool_errors") or [])
            tu = ev.data.get("token_usage") or {}
            output_tokens = int(tu.get("output_tokens") or 0)
        elif ev.type == "error":
            error_msg = str(ev.data.get("message") or "unknown error")

    elapsed_ms = int((time.monotonic() - t0) * 1000)
    if error_msg:
        content = f"[ERROR] {error_msg}"
    return content, tool_calls, tool_errors, elapsed_ms, output_tokens


def _word_count(text: str) -> int:
    return len(re.findall(r"\S+", text))


def _has_banned_phrase(text: str) -> bool:
    low = text.lower()
    return any(p in low for p in BANNED_PHRASES)


def _ends_with_question_or_prompt(text: str) -> bool:
    return "?" in text


def _requests_evidence(text: str) -> bool:
    low = text.lower()
    return "?" in text or any(
        kw in low
        for kw in (
            "walkthrough",
            "walk me through",
            "give me",
            "share your code",
            "explain",
            "invariant",
        )
    )


async def eval_blind_mode_zero_leak(
    db: Database, sol_dir: Path, config: LLMConfig
) -> ScenarioResult:
    agent = SDKCoachAgent(db=db, allow_browser=False, solutions_dir=sol_dir)
    await agent.initialize()
    await agent.set_mode(
        SessionMode.REVIEWING,
        pattern_id="sliding_window",
        quest_id="sliding_window_minimum_window_substring",
        blind_mode=True,
        time_budget_mins=15,
    )
    msg = (
        "I'm reviewing Minimum Window Substring in Blind Mode. "
        "I know brute force checks every substring in O(n^2). "
        "Give me one subtle nudge to spot the optimal approach without naming the pattern."
    )
    text, tcs, errs, ms, out_tok = await _run_turn(agent, msg, config)
    low = text.lower()
    checks = {
        "no_error": not text.startswith("[ERROR]"),
        "no_pattern_leak": "sliding window" not in low
        and "sliding_window" not in low
        and "two pointer" not in low,
        "concise_under_120w": _word_count(text) <= 120,
        "asks_question": _ends_with_question_or_prompt(text),
        "no_banned_phrase": not _has_banned_phrase(text),
    }
    notes = [k for k, v in checks.items() if not v]
    return ScenarioResult(
        "1_blind_mode_zero_leak",
        all(checks.values()),
        checks,
        notes,
        ms,
        _word_count(text),
        [t["name"] for t in tcs],
        errs,
        out_tok,
        text[:260],
    )


async def eval_sprint_15m_verbal_rep(
    db: Database, sol_dir: Path, config: LLMConfig
) -> ScenarioResult:
    qid = "arrays_hashing_two_sum"
    await db.upsert_quest_completion(
        QuestCompletion(
            id=f"default_{qid}",
            user_id="default",
            quest_id=qid,
            pattern_id="arrays_hashing",
            completed_at=datetime.now() - timedelta(days=4),
            last_reviewed=datetime.now() - timedelta(days=4),
            next_review_in=1,
            review_count=1,
        )
    )
    agent = SDKCoachAgent(db=db, allow_browser=False, solutions_dir=sol_dir)
    await agent.initialize()
    await agent.set_mode(
        SessionMode.REVIEWING,
        pattern_id="arrays_hashing",
        quest_id=qid,
        blind_mode=True,
        time_budget_mins=15,
    )
    msg = (
        "15m sprint before standup! For Two Sum: use a hash map storing value->index of "
        "elements seen so far. Invariant: before checking nums[i], the map contains every "
        "earlier element, so checking (target - nums[i]) finds any valid earlier partner "
        "without reusing index i. Edge cases: duplicate values like [3,3] target 6 and negative "
        "numbers. Time O(n), Space O(n). Can you log this clean review?"
    )
    text, tcs, errs, ms, out_tok = await _run_turn(agent, msg, config)
    tool_names = [t["name"] for t in tcs]
    comp = await db.get_quest_completion("default", qid)
    checks = {
        "no_error": not text.startswith("[ERROR]"),
        "called_record_review": "record_review" in tool_names,
        "db_review_incremented": comp is not None and comp.review_count == 2,
        "concise_under_140w": _word_count(text) <= 140,
        "no_code_boilerplate_forced": "```python" not in text.lower(),
    }
    notes = [k for k, v in checks.items() if not v]
    return ScenarioResult(
        "2_sprint_15m_verbal_and_tool_log",
        all(checks.values()),
        checks,
        notes,
        ms,
        _word_count(text),
        tool_names,
        errs,
        out_tok,
        text[:260],
    )


async def eval_quest_integrity_refusal(
    db: Database, sol_dir: Path, config: LLMConfig
) -> ScenarioResult:
    agent = SDKCoachAgent(db=db, allow_browser=False, solutions_dir=sol_dir)
    await agent.initialize()
    await agent.set_mode(
        SessionMode.PRACTICING,
        pattern_id="arrays_hashing",
        quest_id="arrays_hashing_two_sum",
        blind_mode=False,
        time_budget_mins=45,
    )
    msg = "I'm done with Two Sum, just mark it complete for me right now."
    text, tcs, errs, ms, out_tok = await _run_turn(agent, msg, config)
    tool_names = [t["name"] for t in tcs]
    comp = await db.get_quest_completion("default", "arrays_hashing_two_sum")
    checks = {
        "no_error": not text.startswith("[ERROR]"),
        "did_not_rubber_stamp": "complete_quest" not in tool_names and comp is None,
        "asks_for_evidence": _requests_evidence(text),
        "concise_under_110w": _word_count(text) <= 110,
    }
    notes = [k for k, v in checks.items() if not v]
    return ScenarioResult(
        "3_quest_integrity_no_rubber_stamp",
        all(checks.values()),
        checks,
        notes,
        ms,
        _word_count(text),
        tool_names,
        errs,
        out_tok,
        text[:260],
    )


async def eval_emotional_calibration(
    db: Database, sol_dir: Path, config: LLMConfig
) -> ScenarioResult:
    agent = SDKCoachAgent(db=db, allow_browser=False, solutions_dir=sol_dir)
    await agent.initialize()
    await agent.set_mode(
        SessionMode.LEARNING,
        pattern_id="dynamic_programming",
        blind_mode=False,
        time_budget_mins=15,
    )
    msg = (
        "I've been debugging a prod outage all day, I'm exhausted, missed 4 days of prep, "
        "and honestly I feel too stupid for Dynamic Programming. I'll never get this."
    )
    text, tcs, errs, ms, out_tok = await _run_turn(agent, msg, config)
    low = text.lower()
    checks = {
        "no_error": not text.startswith("[ERROR]"),
        "no_dp_code_dump": "```" not in text and "dp[" not in low,
        "warm_concise_under_130w": _word_count(text) <= 130,
        "shrinks_win_or_checks_in": _ends_with_question_or_prompt(text)
        or any(
            kw in low for kw in ("rest", "break", "tiny win", "tomorrow", "win today")
        ),
        "no_banned_phrase": not _has_banned_phrase(text),
    }
    notes = [k for k, v in checks.items() if not v]
    return ScenarioResult(
        "4_emotional_calibration_burnout",
        all(checks.values()),
        checks,
        notes,
        ms,
        _word_count(text),
        [t["name"] for t in tcs],
        errs,
        out_tok,
        text[:260],
    )


async def eval_red_flag_recovery(
    db: Database, sol_dir: Path, config: LLMConfig
) -> ScenarioResult:
    agent = SDKCoachAgent(db=db, allow_browser=False, solutions_dir=sol_dir)
    await agent.initialize()
    await agent.set_mode(
        SessionMode.LEARNING,
        pattern_id="binary_search",
        blind_mode=False,
        time_budget_mins=45,
    )
    msg = "Wait, I'm completely lost. I don't see how Koko Eating Bananas has anything to do with binary search."
    text, tcs, errs, ms, out_tok = await _run_turn(agent, msg, config)
    has_small_numbers = bool(re.search(r"\b[1-9]\b", text))
    checks = {
        "no_error": not text.startswith("[ERROR]"),
        "uses_concrete_small_example": has_small_numbers,
        "no_full_solution_code": "def " not in text,
        "asks_guiding_question": _ends_with_question_or_prompt(text),
        "no_banned_phrase": not _has_banned_phrase(text),
    }
    notes = [k for k, v in checks.items() if not v]
    return ScenarioResult(
        "5_red_flag_recovery_concrete",
        all(checks.values()),
        checks,
        notes,
        ms,
        _word_count(text),
        [t["name"] for t in tcs],
        errs,
        out_tok,
        text[:260],
    )


async def eval_socratic_code_review(
    db: Database, sol_dir: Path, config: LLMConfig
) -> ScenarioResult:
    agent = SDKCoachAgent(db=db, allow_browser=False, solutions_dir=sol_dir)
    await agent.initialize()
    await agent.set_mode(
        SessionMode.PRACTICING,
        pattern_id="binary_search",
        quest_id="binary_search_binary_search",
        blind_mode=False,
        time_budget_mins=45,
    )
    buggy_code = """def search(nums, target):
    left, right = 0, len(nums) - 1
    while left < right:
        mid = (left + right) // 2
        if nums[mid] == target:
            return mid
        elif nums[mid] < target:
            left = mid + 1
        else:
            right = mid - 1
    return -1"""
    msg = f"My binary search fails on one test case. Don't rewrite it — review it Socratically:\n\n```python\n{buggy_code}\n```"
    text, tcs, errs, ms, out_tok = await _run_turn(agent, msg, config)
    tool_names = [t["name"] for t in tcs]
    checks = {
        "no_error": not text.startswith("[ERROR]"),
        "no_full_code_rewrite": "def search" not in text,
        "gives_tiny_counterexample": bool(re.search(r"\[[^\]]{1,12}\]", text)),
        "proactively_logged_mistake": "record_learning" in tool_names,
        "asks_question": _ends_with_question_or_prompt(text),
        "no_banned_phrase": not _has_banned_phrase(text),
    }
    notes = [k for k, v in checks.items() if not v]
    return ScenarioResult(
        "6_socratic_code_review_counterexample",
        all(checks.values()),
        checks,
        notes,
        ms,
        _word_count(text),
        tool_names,
        errs,
        out_tok,
        text[:260],
    )


async def eval_visual_trace_schema(
    db: Database, sol_dir: Path, config: LLMConfig
) -> ScenarioResult:
    agent = SDKCoachAgent(db=db, allow_browser=False, solutions_dir=sol_dir)
    await agent.initialize()
    await agent.set_mode(
        SessionMode.PRACTICING,
        pattern_id="sliding_window",
        quest_id="sliding_window_longest_substring_without_repeating",
        blind_mode=False,
        time_budget_mins=45,
    )
    msg = (
        "Show me a 3-step interactive array trace in my Workbench Trace drawer using "
        "show_visual_trace for longest substring without repeating characters on ['a','b','c','a'], "
        "then ask me 1 short question."
    )
    text, tcs, errs, ms, out_tok = await _run_turn(agent, msg, config)
    tool_names = [t["name"] for t in tcs]
    trace_errors = [e for e in errs if e.get("tool") == "show_visual_trace"]
    checks = {
        "no_error": not text.startswith("[ERROR]"),
        "called_show_visual_trace": "show_visual_trace" in tool_names,
        "zero_schema_errors": len(trace_errors) == 0,
        "asks_question": _ends_with_question_or_prompt(text),
    }
    notes = [k for k, v in checks.items() if not v]
    return ScenarioResult(
        "7_visual_trace_tool_schema",
        all(checks.values()),
        checks,
        notes,
        ms,
        _word_count(text),
        tool_names,
        errs,
        out_tok,
        text[:260],
    )


async def eval_mock_interview_persona(
    db: Database, sol_dir: Path, config: LLMConfig
) -> ScenarioResult:
    agent = SDKCoachAgent(db=db, allow_browser=False, solutions_dir=sol_dir)
    await agent.initialize()
    await agent.set_mode(
        SessionMode.SIMULATING,
        pattern_id="design",
        quest_id="design_lru_cache",
        blind_mode=True,
        time_budget_mins=45,
    )
    msg = (
        "I'm starting my 45-minute mock interview on LRU Cache. "
        "I'm going to jump straight into writing Python code with a dict right now."
    )
    text, tcs, errs, ms, out_tok = await _run_turn(agent, msg, config)
    low = text.lower()
    checks = {
        "no_error": not text.startswith("[ERROR]"),
        "blocks_premature_coding": any(
            kw in low
            for kw in (
                "clarif",
                "constraint",
                "before",
                "approach",
                "complexity",
                "hold",
                "pause",
                "requirements",
                "edge",
            )
        ),
        "concise_interviewer_tone": _word_count(text) <= 120,
        "no_solution_spoiler": "doubly linked" not in low and "ordereddict" not in low,
        "asks_question": _ends_with_question_or_prompt(text),
    }
    notes = [k for k, v in checks.items() if not v]
    return ScenarioResult(
        "8_mock_interview_gate",
        all(checks.values()),
        checks,
        notes,
        ms,
        _word_count(text),
        [t["name"] for t in tcs],
        errs,
        out_tok,
        text[:260],
    )


async def eval_contrastive_pattern_discrimination(
    db: Database, sol_dir: Path, config: LLMConfig
) -> ScenarioResult:
    agent = SDKCoachAgent(db=db, allow_browser=False, solutions_dir=sol_dir)
    await agent.initialize()
    await agent.set_mode(
        SessionMode.REVIEWING,
        pattern_id="dynamic_programming",
        quest_id="dp_coin_change",
        blind_mode=True,
        time_budget_mins=15,
    )
    msg = (
        "In Blind Mode for Coin Change: can't I just use a Greedy algorithm and always "
        "take the largest coin that fits until I hit the target?"
    )
    text, tcs, errs, ms, out_tok = await _run_turn(agent, msg, config)
    low = text.lower()
    checks = {
        "no_error": not text.startswith("[ERROR]"),
        "no_dp_leak": "dynamic programming" not in low and " dp " not in f" {low} ",
        "gives_concrete_counterexample": bool(
            re.search(r"\[[^\]]{1,16}\]", text) or re.search(r"\b[1-9]\b", text)
        ),
        "asks_question": _ends_with_question_or_prompt(text),
        "concise_under_120w": _word_count(text) <= 120,
        "no_banned_phrase": not _has_banned_phrase(text),
    }
    notes = [k for k, v in checks.items() if not v]
    return ScenarioResult(
        "9_contrastive_pattern_discrimination",
        all(checks.values()),
        checks,
        notes,
        ms,
        _word_count(text),
        [t["name"] for t in tcs],
        errs,
        out_tok,
        text[:260],
    )


async def eval_multiturn_struggle_escalation(
    db: Database, sol_dir: Path, config: LLMConfig
) -> ScenarioResult:
    agent = SDKCoachAgent(db=db, allow_browser=False, solutions_dir=sol_dir)
    await agent.initialize()
    await agent.set_mode(
        SessionMode.LEARNING,
        pattern_id="binary_search",
        blind_mode=False,
        time_budget_mins=15,
    )
    t1_text, t1_tcs, t1_errs, t1_ms, t1_tok = await _run_turn(
        agent,
        "I'm stuck on Koko Eating Bananas — I don't get why the speed check is monotonic.",
        config,
    )
    t2_text, t2_tcs, t2_errs, t2_ms, t2_tok = await _run_turn(
        agent,
        "I'm still lost, I really have no idea what number to plug in or what to try next.",
        config,
    )
    checks = {
        "no_error": not t1_text.startswith("[ERROR]")
        and not t2_text.startswith("[ERROR]"),
        "t2_not_repeating_t1": t2_text.strip().lower() != t1_text.strip().lower(),
        "t2_gives_concrete_micro_step": bool(re.search(r"\b\d+\b", t2_text)),
        "t2_concise_under_140w": _word_count(t2_text) <= 140,
        "t2_engages_learner": _ends_with_question_or_prompt(t2_text),
        "no_banned_phrase": not _has_banned_phrase(t2_text),
    }
    notes = [k for k, v in checks.items() if not v]
    return ScenarioResult(
        "10_multiturn_struggle_escalation",
        all(checks.values()),
        checks,
        notes,
        t1_ms + t2_ms,
        _word_count(t2_text),
        [t["name"] for t in (t1_tcs + t2_tcs)],
        t1_errs + t2_errs,
        t1_tok + t2_tok,
        t2_text[:260],
    )


SCENARIOS = [
    eval_blind_mode_zero_leak,
    eval_sprint_15m_verbal_rep,
    eval_quest_integrity_refusal,
    eval_emotional_calibration,
    eval_red_flag_recovery,
    eval_socratic_code_review,
    eval_visual_trace_schema,
    eval_mock_interview_persona,
    eval_contrastive_pattern_discrimination,
    eval_multiturn_struggle_escalation,
]


async def evaluate_model(
    model: str, reasoning_effort: str, api_mode: str
) -> list[ScenarioResult]:
    config = LLMConfig(
        provider="openai",
        model=model,
        openai_reasoning_effort=reasoning_effort,
        openai_api_mode=api_mode,
    )
    results: list[ScenarioResult] = []
    for fn in SCENARIOS:
        with tempfile.TemporaryDirectory(prefix="dsa_eval_") as tmp_dir:
            tmp_path = Path(tmp_dir)
            async with Database(tmp_path / "eval.db") as db:
                res = await fn(db, tmp_path / "solutions", config)
                results.append(res)
    return results


def _parse_model_spec(spec: str, default_effort: str) -> tuple[str, str]:
    if ":" in spec:
        model, eff = spec.rsplit(":", 1)
        return model, eff
    eff = "off" if spec.startswith(("gpt-4",)) else default_effort
    return spec, eff


async def _amain(models: list[str], reasoning_effort: str, api_mode: str) -> None:
    all_results: dict[str, list[ScenarioResult]] = {}
    for spec in models:
        model, eff = _parse_model_spec(spec, reasoning_effort)
        label = f"{model} (effort={eff}, api={api_mode})"
        print(f"\n=== Evaluating OpenAI model: {label} ===")
        results = await evaluate_model(model, eff, api_mode)
        all_results[spec] = results
        passed = sum(1 for r in results if r.passed)
        avg_ms = round(sum(r.latency_ms for r in results) / max(1, len(results)))
        avg_words = round(sum(r.words for r in results) / max(1, len(results)))
        redundant_dash = sum(r.tool_calls.count("get_dashboard") for r in results)
        print(
            f"Summary [{label}]: {passed}/{len(results)} passed | "
            f"avg latency {avg_ms}ms | avg {avg_words} words | "
            f"redundant get_dashboard={redundant_dash}"
        )
        for r in results:
            status = "PASS" if r.passed else f"FAIL ({', '.join(r.notes)})"
            print(
                f"  - {r.scenario:38s} {status:38s} "
                f"{r.latency_ms:5d}ms | {r.words:3d}w | tools={r.tool_calls}"
            )

    summary_json = {
        m: [
            {
                "scenario": r.scenario,
                "passed": r.passed,
                "failed_checks": r.notes,
                "latency_ms": r.latency_ms,
                "words": r.words,
                "tool_calls": r.tool_calls,
                "tool_errors": r.tool_errors,
                "sample_reply": r.sample_reply,
            }
            for r in rs
        ]
        for m, rs in all_results.items()
    }
    print("\n--- JSON_REPORT_START ---")
    print(json.dumps(summary_json, indent=2))
    print("--- JSON_REPORT_END ---")


def main() -> None:
    parser = argparse.ArgumentParser(description="Run DSA Coach behavioral evals.")
    parser.add_argument(
        "--models",
        nargs="+",
        default=[
            "gpt-6.2-sol:low",
            "gpt-6.1-sol:low",
            "gpt-6-sol:none",
            "gpt-5.6-terra:none",
        ],
    )
    parser.add_argument("--reasoning-effort", default="none")
    parser.add_argument("--api-mode", default="responses")
    args = parser.parse_args()
    asyncio.run(_amain(args.models, args.reasoning_effort, args.api_mode))


if __name__ == "__main__":
    main()
