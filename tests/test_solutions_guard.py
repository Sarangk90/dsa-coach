"""Tests must never touch the user's real ``solutions/`` folder."""

import os
from pathlib import Path

import pytest

from dsa_coach import paths
from dsa_coach.solution import ensure_quest_solution_file

REAL_SOLUTIONS_DIR = paths.get_repo_root() / "solutions"
QUEST = {"pattern": "guard_check", "title": "Guard Check"}


def test_default_solutions_folder_is_temporary(tmp_path: Path) -> None:
    filepath, existed = ensure_quest_solution_file(QUEST, "guard_check")

    assert not existed
    assert filepath.is_relative_to(tmp_path)


@pytest.mark.parametrize(
    "change",
    [
        lambda target, tmp: target.write_text("x"),
        lambda target, tmp: os.close(os.open(target, os.O_WRONLY | os.O_CREAT)),
        lambda target, tmp: target.mkdir(parents=True),
        lambda target, tmp: os.replace(tmp / "new.py", target),
        lambda target, tmp: target.unlink(),
    ],
    ids=["write", "os_open", "mkdir", "replace", "unlink"],
)
def test_change_to_real_solutions_is_blocked_and_recorded(
    change, tmp_path: Path, blocked_solution_writes: list[str]
) -> None:
    (tmp_path / "new.py").write_text("x")
    target = REAL_SOLUTIONS_DIR / "guard_check.py"

    with pytest.raises(PermissionError, match="real solutions"):
        change(target, tmp_path)

    assert not target.exists()
    assert len(blocked_solution_writes) == 1
    blocked_solution_writes.clear()  # expected here, so do not fail at teardown
