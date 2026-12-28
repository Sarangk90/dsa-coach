"""Tools of the coach. The import of a module registers its tools, in this order."""

from . import (
    curriculum_overview,
    evidence,
    pattern_learning,
    progress_review,
    session_quest,
    visual_trace,
)
from .registry import ToolRegistry, ToolResult, tool

__all__ = [
    "ToolRegistry",
    "ToolResult",
    "tool",
    "curriculum_overview",
    "evidence",
    "pattern_learning",
    "progress_review",
    "session_quest",
    "visual_trace",
]
