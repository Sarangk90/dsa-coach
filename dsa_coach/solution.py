"""Solution file creation and starter template management."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from dsa_coach import paths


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
