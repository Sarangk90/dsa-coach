"""LLM message/tool formatting and Anthropic prompt-caching helpers.

Pure transformation functions with no network I/O, shared by `dsa_coach/ai/client.py`.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any


@dataclass
class ToolResult:
    """Result of executing a tool call."""

    tool_use_id: str
    content: str
    is_error: bool = False


def _with_single_cache_breakpoint(messages: list[dict]) -> list[dict]:
    """Return a copy of `messages` with exactly one cache_control breakpoint.

    Anthropic caches the conversation prefix up to a `cache_control` marker.
    The tool-orchestration loop in SDKCoachAgent resends the same growing
    `messages` list on every iteration (only appending, never rewriting), so
    naively adding a fresh marker each call without removing the previous
    one would accumulate breakpoints across iterations and exceed
    Anthropic's 4-breakpoint-per-request limit (a 400 error). This strips
    any stale markers first, then marks only the last content block of the
    last message, so a request always carries at most one message-side
    breakpoint regardless of how many iterations already ran.

    Returns a new list (messages/blocks are shallow-copied where modified);
    the input is never mutated.
    """
    if not messages:
        return messages

    cleaned: list[dict] = []
    for msg in messages:
        content = msg.get("content")
        if isinstance(content, list):
            new_content = [
                {k: v for k, v in block.items() if k != "cache_control"}
                if isinstance(block, dict)
                else block
                for block in content
            ]
            cleaned.append({**msg, "content": new_content})
        else:
            cleaned.append(dict(msg))

    last_content = cleaned[-1].get("content")
    if isinstance(last_content, list) and last_content:
        last_block = last_content[-1]
        if isinstance(last_block, dict):
            last_content[-1] = {**last_block, "cache_control": {"type": "ephemeral"}}
    elif isinstance(last_content, str):
        cleaned[-1]["content"] = [
            {
                "type": "text",
                "text": last_content,
                "cache_control": {"type": "ephemeral"},
            }
        ]

    return cleaned


def _flatten_system_blocks(system_prompt: str | list[dict[str, Any]]) -> str:
    """Flatten Anthropic-style system content blocks into a plain string.

    OpenAI's system message must be a plain string; it has no equivalent of
    Anthropic's cache_control blocks, so callers on that path just join text.
    """
    if isinstance(system_prompt, str):
        return system_prompt
    return "\n\n".join(block.get("text", "") for block in system_prompt)


def _convert_tools_to_openai(anthropic_tools: list[dict]) -> list[dict]:
    """Convert Anthropic tool format to OpenAI Chat Completions function format."""
    openai_tools = []
    for tool in anthropic_tools:
        openai_tools.append(
            {
                "type": "function",
                "function": {
                    "name": tool["name"],
                    "description": tool.get("description", ""),
                    "parameters": tool.get(
                        "input_schema", {"type": "object", "properties": {}}
                    ),
                },
            }
        )
    return openai_tools


def _convert_tools_to_openai_responses(anthropic_tools: list[dict]) -> list[dict]:
    """Convert Anthropic tool format to OpenAI Responses API function tool format.

    Sets ``strict=False`` so optional JSON-schema parameters (Pydantic defaults,
    optional fields) work without requiring ``additionalProperties: false`` on
    every nested object.
    """
    responses_tools = []
    for tool in anthropic_tools:
        responses_tools.append(
            {
                "type": "function",
                "name": tool["name"],
                "description": tool.get("description", ""),
                "parameters": tool.get(
                    "input_schema", {"type": "object", "properties": {}}
                ),
                "strict": False,
            }
        )
    return responses_tools


def _convert_messages_to_openai_responses(messages: list[dict]) -> list[dict]:
    """Convert Anthropic-format conversation messages to OpenAI Responses API input items.

    Translates:
    - Plain ``user`` / ``assistant`` messages -> ``{"role": ..., "content": ...}``
    - Assistant ``tool_use`` blocks -> ``{"type": "function_call", "call_id", "name", "arguments"}``
    - User ``tool_result`` blocks -> ``{"type": "function_call_output", "call_id", "output"}``
    - Skips Anthropic ``thinking`` blocks which are not valid Responses input items.
    """
    items: list[dict[str, Any]] = []

    for msg in messages:
        role = msg.get("role")
        content = msg.get("content")

        if isinstance(content, str):
            items.append({"role": role, "content": content})
            continue

        if not isinstance(content, list):
            continue

        if role == "assistant":
            text_parts: list[str] = []
            fn_calls: list[dict[str, Any]] = []
            for block in content:
                if not isinstance(block, dict):
                    continue
                btype = block.get("type")
                if btype == "text":
                    text = block.get("text", "")
                    if text:
                        text_parts.append(text)
                elif btype == "tool_use":
                    fn_calls.append(
                        {
                            "type": "function_call",
                            "call_id": block.get("id", ""),
                            "name": block.get("name", ""),
                            "arguments": json.dumps(block.get("input", {})),
                        }
                    )
            if text_parts:
                items.append({"role": "assistant", "content": "\n".join(text_parts)})
            items.extend(fn_calls)

        elif role == "user":
            tool_outputs: list[dict[str, Any]] = []
            text_parts = []
            for block in content:
                if not isinstance(block, dict):
                    continue
                btype = block.get("type")
                if btype == "tool_result":
                    tool_outputs.append(
                        {
                            "type": "function_call_output",
                            "call_id": block.get("tool_use_id", ""),
                            "output": block.get("content", ""),
                        }
                    )
                elif btype == "text":
                    text = block.get("text", "")
                    if text:
                        text_parts.append(text)
            items.extend(tool_outputs)
            if text_parts:
                items.append({"role": "user", "content": "\n".join(text_parts)})

    return items


def _convert_messages_to_openai(messages: list[dict]) -> list[dict]:
    """Convert Anthropic-format messages to OpenAI format.

    Handles:
    - Assistant messages with tool_use blocks in content -> tool_calls array
    - User messages with tool_result blocks in content -> separate tool messages
    - Plain text messages are passed through unchanged
    """
    openai_messages = []

    for msg in messages:
        role = msg.get("role")
        content = msg.get("content")

        if "tool_calls" in msg or isinstance(content, str) or content is None:
            openai_messages.append(msg)
            continue

        if isinstance(content, list):
            if role == "assistant":
                text_parts = []
                tool_calls = []

                for block in content:
                    if isinstance(block, dict):
                        if block.get("type") == "text":
                            text_parts.append(block.get("text", ""))
                        elif block.get("type") == "tool_use":
                            tool_calls.append(
                                {
                                    "id": block.get("id"),
                                    "type": "function",
                                    "function": {
                                        "name": block.get("name"),
                                        "arguments": json.dumps(block.get("input", {})),
                                    },
                                }
                            )

                assistant_msg: dict[str, Any] = {
                    "role": "assistant",
                    "content": "\n".join(text_parts) if text_parts else None,
                }
                if tool_calls:
                    assistant_msg["tool_calls"] = tool_calls

                openai_messages.append(assistant_msg)

            elif role == "user":
                tool_results = []
                text_parts = []

                for block in content:
                    if isinstance(block, dict):
                        if block.get("type") == "tool_result":
                            tool_results.append(
                                {
                                    "role": "tool",
                                    "tool_call_id": block.get("tool_use_id"),
                                    "content": block.get("content", ""),
                                }
                            )
                        elif block.get("type") == "text":
                            text_parts.append(block.get("text", ""))

                if tool_results:
                    openai_messages.extend(tool_results)
                elif text_parts:
                    openai_messages.append(
                        {"role": "user", "content": "\n".join(text_parts)}
                    )
            else:
                openai_messages.append(msg)
        else:
            openai_messages.append(msg)

    return openai_messages


def format_tool_result_for_anthropic(tool_results: list[ToolResult]) -> list[dict]:
    """Format tool results for Anthropic API."""
    return [
        {
            "type": "tool_result",
            "tool_use_id": result.tool_use_id,
            "content": result.content,
            "is_error": result.is_error,
        }
        for result in tool_results
    ]


def format_tool_result_for_openai(tool_results: list[ToolResult]) -> list[dict]:
    """Format tool results for OpenAI API."""
    return [
        {
            "role": "tool",
            "tool_call_id": result.tool_use_id,
            "content": result.content,
        }
        for result in tool_results
    ]
