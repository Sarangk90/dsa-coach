"""Tools that record what the learner explained and which solutions were shown."""

from __future__ import annotations

from dataclasses import asdict

from ..services.attempts import FinishResult
from .registry import ToolResult


def finish_message(result: FinishResult) -> ToolResult:
    """Tell the coach what was saved. An unfinished proof is not an error."""
    return ToolResult(success=True, data=asdict(result), message=result.message)
