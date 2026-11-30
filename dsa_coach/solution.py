from pathlib import Path
from typing import Any

from dsa_coach import paths


def create_solution_file(problem: dict[str, Any]) -> Path:
    """
    Create a solution file for the problem.

    Uses pattern_id for directory structure: solutions/<pattern_id>/<problem_id>.py
    Pattern IDs are now human-readable slugs like 'sliding_window', 'binary_search'.
    """
    # Use pattern_id (now human-readable), fall back to sanitized pattern_name
    pattern_id = problem.get("pattern_id")
    pattern_name = problem.get("pattern_name", pattern_id or "misc")
    if pattern_id:
        pattern_dir = pattern_id
    else:
        pattern_dir = pattern_name.replace(" ", "_").replace("&", "and").lower()

    target_dir = paths.SOLUTIONS_DIR / pattern_dir
    target_dir.mkdir(parents=True, exist_ok=True)

    # Prefer problem_id; fall back to id if needed.
    problem_id = problem.get("problem_id", problem.get("id", "unknown"))
    filename = f"{problem_id}.py"
    filepath = target_dir / filename

    if not filepath.exists():
        # Create file with enhanced template
        template = problem.get("template", "# Your solution here\n")

        # New V2 fields
        problem_name = problem.get("problem_name", problem.get("title", "Unknown"))
        concept_name = problem.get("concept_name", "N/A")
        difficulty = problem.get("difficulty", "N/A")
        url = problem.get("url", problem.get("link", "N/A"))
        estimated_time = problem.get("estimated_time_minutes", "N/A")
        reason = problem.get("reason_for_selection", "")
        approaches = problem.get("solution_approaches", [])

        content = f'''"""
Quest: {problem_name}
Pattern: {pattern_name}
Concept: {concept_name}
Difficulty: {difficulty}
Estimated Time: {estimated_time} minutes
Link: {url}

{f"Why this problem: {reason}" if reason else ""}

{f"Approaches: {', '.join(approaches)}" if approaches else ""}

Use DIVE Protocol:
- D: Decode the problem
- I: Identify the pattern
- V: Visualize with examples
- E: Execute your solution
- E: Evaluate complexity
"""

{template}


# Test your solution
if __name__ == "__main__":
    # Add test cases here
    pass
'''
        with filepath.open("w") as f:
            f.write(content)

    return filepath


def get_solution_path(problem: dict[str, Any]) -> Path:
    """Get the path where a problem's solution file should be stored."""
    pattern_id = problem.get("pattern_id")
    if pattern_id:
        pattern_dir = pattern_id
    else:
        pattern_name = problem.get("pattern_name", "misc")
        pattern_dir = pattern_name.replace(" ", "_").replace("&", "and").lower()
    problem_id = problem.get("problem_id", problem.get("id", "unknown"))
    return Path(paths.SOLUTIONS_DIR / pattern_dir / f"{problem_id}.py")


def ensure_quest_solution_file(
    quest: dict[str, Any],
    quest_id: str,
    solutions_dir: Path | None = None,
) -> tuple[Path, bool]:
    """Create a quest's starter solution file if it does not already exist.

    Returns ``(filepath, existed)`` where ``existed`` is True when the file
    was already present on disk.
    """
    base_dir = solutions_dir if solutions_dir is not None else paths.SOLUTIONS_DIR
    pattern = quest.get("pattern", "unknown")
    target_dir = base_dir / pattern
    target_dir.mkdir(parents=True, exist_ok=True)

    solution_file = target_dir / f"{quest_id}.py"
    if solution_file.exists():
        return solution_file, True

    title = quest.get("title", quest_id)
    from dsa_coach.runner.problem_specs import get_problem_spec

    spec = get_problem_spec(quest_id)
    template = (
        spec.starter_code
        if spec is not None
        else quest.get(
            "template",
            f"# Solution for {title}\n\n# Your code here\n",
        )
    )
    header = f'''"""
{title}
{"=" * len(title)}

Difficulty: {quest.get("difficulty", "medium").upper()}
Pattern: {pattern}
Link: {quest.get("link", "")}

DIVE Protocol:
1. Decode: Understand the problem completely
2. Identify: Recognize the pattern
3. Visualize: Draw examples and edge cases
4. Execute: Write clean code
5. Evaluate: Test with examples
"""

{template}
'''
    solution_file.write_text(header)
    return solution_file, False
