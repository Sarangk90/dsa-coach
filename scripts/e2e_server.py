"""Deterministic local FastAPI server for repeatable Playwright E2E functional tests.

Starts the real FastAPI app serving the built React app (`frontend/dist`) against
a fresh isolated temp SQLite DB and temp `solutions/` directory, with mocked LLM
streaming (including extended thinking and `show_visual_trace` tool calls).
"""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
from pathlib import Path

# Ensure project root is importable when launched from frontend/ by Playwright.
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import uvicorn  # noqa: E402

import dsa_coach.ai.client as ai_client  # noqa: E402
from dsa_coach.ai.client import LLMResponse, StreamChunk, ToolCall  # noqa: E402
from dsa_coach.api.app import create_app  # noqa: E402


async def _mock_stream_ai_response_with_tools(
    messages, system_prompt, tools, max_tokens=4096, enable_thinking=None, config=None
):
    """Deterministic streaming responder supporting thinking, prose, and visual traces."""
    last_msg = messages[-1] if messages else {}
    raw_content = last_msg.get("content", "")
    is_tool_followup = isinstance(raw_content, list) and any(
        isinstance(b, dict) and b.get("type") == "tool_result" for b in raw_content
    )
    user_text = raw_content if isinstance(raw_content, str) else ""

    if is_tool_followup:
        # Differentiate start_quest tool followup from visual trace followup
        tool_result_text = " ".join(
            str(b.get("content", "")) for b in raw_content if isinstance(b, dict)
        )
        if (
            "arrays_hashing_two_sum" in tool_result_text
            or "Two Sum" in tool_result_text
        ):
            reply_text = (
                "Opened **Two Sum** in your Code Workbench with a clean starter stub and local tests. "
                "Give it a cold shot and hit **Run** when ready!"
            )
            yield StreamChunk(type="text_delta", text=reply_text)
            yield StreamChunk(
                type="response_complete",
                response=LLMResponse(
                    content=reply_text,
                    tool_calls=[],
                    stop_reason="end_turn",
                    input_tokens=140,
                    output_tokens=28,
                ),
            )
            return
        yield StreamChunk(
            type="text_delta",
            text=(
                "I opened an interactive step-by-step trace in your Workbench drawer. "
                "Here is the same idea inline:\n\n"
                "```dsviz\n"
                '{"kind":"array","title":"Inline pointer trace","steps":['
                '{"label":"Start","explanation":"Compare both ends.","values":[2,7,11,15],'
                '"pointers":{"L":0,"R":3}},'
                '{"label":"Move right pointer","explanation":"The sum is too large, so R moves left.",'
                '"values":[2,7,11,15],"pointers":{"L":0,"R":2}}]}\n'
                "```\n\n"
                "```mermaid\n"
                "graph TD\n"
                "  A[Compare ends] --> B{Sum matches?}\n"
                "  B -- No --> C[Move a pointer]\n"
                "```\n\n"
            ),
        )
        yield StreamChunk(
            type="text_delta",
            text="Before advancing to step 2, which pointer moves and why?",
        )
        yield StreamChunk(
            type="response_complete",
            response=LLMResponse(
                content=(
                    "I opened an interactive step-by-step trace in your Workbench drawer. "
                    "Here is the same idea inline:\n\n"
                    "```dsviz\n"
                    '{"kind":"array","title":"Inline pointer trace","steps":['
                    '{"label":"Start","explanation":"Compare both ends.","values":[2,7,11,15],'
                    '"pointers":{"L":0,"R":3}},'
                    '{"label":"Move right pointer","explanation":"The sum is too large, so R moves left.",'
                    '"values":[2,7,11,15],"pointers":{"L":0,"R":2}}]}\n'
                    "```\n\n"
                    "```mermaid\n"
                    "graph TD\n"
                    "  A[Compare ends] --> B{Sum matches?}\n"
                    "  B -- No --> C[Move a pointer]\n"
                    "```\n\n"
                    "Before advancing to step 2, which pointer moves and why?"
                ),
                thinking="",
                thinking_signature="",
                tool_calls=[],
                stop_reason="end_turn",
                input_tokens=180,
                output_tokens=30,
            ),
        )
        return

    if user_text == "Teach me this again.":
        text = '\x60\x60\x60qna\n{"question":"Where should we start?","options":["Help me start from scratch","Just the key idea","Show code"]}\n\x60\x60\x60'
        yield StreamChunk(type="text_delta", text=text)
        yield StreamChunk(type="response_complete", response=LLMResponse(content=text))
        return

    if "scratch example" in user_text.lower():
        text = "Try this example.\n\n```python\nnums = [3, 4, 8]\ntotal = 0\nfor i, n in enumerate(nums):\n    total += n\nprint(total)\n```"
        yield StreamChunk(type="text_delta", text=text)
        yield StreamChunk(type="response_complete", response=LLMResponse(content=text))
        return

    if "trace" in user_text.lower() or "visual" in user_text.lower():
        yield StreamChunk(
            type="thinking_delta",
            text="Learner wants to visualize pointer transitions. I will emit a 2-step array trace.",
        )
        yield StreamChunk(
            type="response_complete",
            response=LLMResponse(
                content="",
                thinking="Learner wants to visualize pointer transitions. I will emit a 2-step array trace.",
                thinking_signature="e2e-sig-trace",
                tool_calls=[
                    ToolCall(
                        id="e2e_trace_1",
                        name="show_visual_trace",
                        arguments={
                            "kind": "array",
                            "title": "Sliding Window Trace",
                            "subtitle": "Expanding right then shrinking left",
                            "steps": [
                                {
                                    "label": "Expand right pointer to cover ABC",
                                    "explanation": "Window [0..5] now contains A, B, and C.",
                                    "prediction_prompt": "Now that the window is valid, which pointer should move next?",
                                    "state": {"left": 0, "right": 5, "best": 6},
                                    "values": ["A", "D", "O", "B", "E", "C"],
                                    "pointers": {"L": 0, "R": 5},
                                    "window": [0, 5],
                                },
                                {
                                    "label": "Shrink left pointer past A",
                                    "explanation": "Dropping index 0 breaks validity, so we resume expanding R.",
                                    "prediction_prompt": "Why does dropping index 0 break the invariant?",
                                    "state": {"left": 1, "right": 5, "best": 6},
                                    "values": ["A", "D", "O", "B", "E", "C"],
                                    "pointers": {"L": 1, "R": 5},
                                    "window": [1, 5],
                                },
                            ],
                        },
                    )
                ],
                stop_reason="tool_use",
                input_tokens=120,
                output_tokens=40,
            ),
        )
        return

    if "in code" in user_text.lower() or "let's code" in user_text.lower():
        yield StreamChunk(
            type="response_complete",
            response=LLMResponse(
                content="",
                tool_calls=[
                    ToolCall(
                        id="e2e_start_quest_1",
                        name="start_quest",
                        arguments={"quest_id": "arrays_hashing_two_sum"},
                    )
                ],
                stop_reason="tool_use",
                input_tokens=110,
                output_tokens=20,
            ),
        )
        return

    if "quiz" in user_text.lower() or "qna" in user_text.lower():
        qna_reply = (
            "Quick pattern check — no labels, just constraints:\n\n"
            "```qna\n"
            '{"question":"Find the shortest contiguous subarray with sum >= target (positive integers). Which pattern eliminates O(n^2)?",'
            '"options":["Sliding Window","Binary Search","Greedy","Dynamic Programming"],'
            '"pattern_id":"sliding_window","correct_option":"Sliding Window","allow_custom":true}\n'
            "```\n"
        )
        yield StreamChunk(type="text_delta", text=qna_reply)
        yield StreamChunk(
            type="response_complete",
            response=LLMResponse(
                content=qna_reply,
                tool_calls=[],
                stop_reason="end_turn",
                input_tokens=95,
                output_tokens=45,
            ),
        )
        return

    yield StreamChunk(
        type="thinking_delta",
        text="Check the learner's intuition and ask one focused Socratic invariant question.",
    )
    reply = (
        "Good instinct! Before writing code, **what invariant** guarantees your hash map "
        "lookup runs in $O(1)$ per element?"
    )
    yield StreamChunk(type="text_delta", text=reply)
    yield StreamChunk(
        type="response_complete",
        response=LLMResponse(
            content=reply,
            thinking="Check the learner's intuition and ask one focused Socratic invariant question.",
            thinking_signature="e2e-sig-1",
            tool_calls=[],
            stop_reason="end_turn",
            input_tokens=90,
            output_tokens=25,
        ),
    )


def main() -> None:
    port = int(os.environ.get("E2E_PORT", "8765"))
    seed_db = os.environ.get("E2E_SEED_DB")
    ai_client.stream_ai_response_with_tools = _mock_stream_ai_response_with_tools  # type: ignore[assignment]

    with tempfile.TemporaryDirectory(prefix="dsa_coach_e2e_") as tmp_dir:
        tmp_path = Path(tmp_dir)
        db_path = tmp_path / "e2e.db"
        if seed_db:
            src = Path(seed_db).resolve()
            if src.exists():
                shutil.copy2(src, db_path)
        app = create_app(
            db_path=db_path,
            solutions_dir=tmp_path / "solutions",
        )
        uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")


if __name__ == "__main__":
    main()
