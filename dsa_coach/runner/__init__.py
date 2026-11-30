"""Trusted local Python 3 solution runner, curated ProblemSpecs, and jedi autocomplete."""

from .completer import get_python_completions
from .executor import RunResult, TestCaseOutcome, run_solution_code
from .problem_specs import ProblemSpec, get_problem_spec, list_problem_spec_ids

__all__ = [
    "ProblemSpec",
    "RunResult",
    "TestCaseOutcome",
    "get_problem_spec",
    "get_python_completions",
    "list_problem_spec_ids",
    "run_solution_code",
]
