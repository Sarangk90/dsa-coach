"""Consolidated tools — backward-compatible re-export facade.

Workflow-level tools are defined in their category modules:
- session_quest.py: get_dashboard, start_quest, complete_quest, get_hint, set_curriculum_mode
- pattern_learning.py: list_patterns, get_pattern_details, diagnose_understanding, record_learning, get_teaching_context
- progress_review.py: get_progress_summary, record_review, reschedule_review, manage_solution, review_code
- curriculum_overview.py: get_curriculum_overview
- evidence.py: show_solution, record_explanation, suggest_miss
"""

from .curriculum_overview import get_curriculum_overview
from .evidence import record_explanation, show_solution, suggest_miss
from .pattern_learning import (
    diagnose_understanding,
    get_pattern_details,
    get_teaching_context,
    list_patterns,
    record_learning,
)
from .progress_review import (
    get_progress_summary,
    manage_solution,
    record_review,
    reschedule_review,
    review_code,
)
from .session_quest import (
    complete_quest,
    get_dashboard,
    get_hint,
    set_curriculum_mode,
    start_quest,
)
from .visual_trace import show_visual_trace

__all__ = [
    "get_dashboard",
    "start_quest",
    "complete_quest",
    "get_hint",
    "set_curriculum_mode",
    "list_patterns",
    "get_pattern_details",
    "diagnose_understanding",
    "record_learning",
    "get_teaching_context",
    "get_progress_summary",
    "record_review",
    "reschedule_review",
    "manage_solution",
    "review_code",
    "get_curriculum_overview",
    "show_visual_trace",
    "show_solution",
    "record_explanation",
    "suggest_miss",
]
