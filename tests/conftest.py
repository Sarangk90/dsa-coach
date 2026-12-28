import shutil

import pytest

from dsa_coach import paths


@pytest.fixture(autouse=True)
def _disable_langfuse_tracing(monkeypatch):
    """Ensure tests never send real traces, even if `.env` has real Langfuse creds.

    Mirrors how LLM calls themselves are mocked: Langfuse tracing is an
    external side effect and must not fire during tests.
    """
    monkeypatch.delenv("LANGFUSE_PUBLIC_KEY", raising=False)
    monkeypatch.delenv("LANGFUSE_SECRET_KEY", raising=False)


@pytest.fixture
def mock_workspace(tmp_path):
    """
    Creates a temporary workspace with necessary files and directories.
    Monkeypatches dsa_coach.paths to point to this workspace.
    """
    # Create temp directories
    temp_solutions = tmp_path / "solutions"
    temp_solutions.mkdir()

    # Copy quests.json (read-only reference)
    shutil.copy(paths.QUESTS_FILE, tmp_path / "quests.json")

    # Monkeypatch paths
    # We need to patch the module-level variables in dsa_coach.paths
    import dsa_coach.paths

    orig_base_dir = dsa_coach.paths.BASE_DIR
    orig_quests = dsa_coach.paths.QUESTS_FILE
    orig_solutions = dsa_coach.paths.SOLUTIONS_DIR

    dsa_coach.paths.BASE_DIR = tmp_path
    dsa_coach.paths.QUESTS_FILE = tmp_path / "quests.json"
    dsa_coach.paths.SOLUTIONS_DIR = temp_solutions

    yield tmp_path

    # Restore paths
    dsa_coach.paths.BASE_DIR = orig_base_dir
    dsa_coach.paths.QUESTS_FILE = orig_quests
    dsa_coach.paths.SOLUTIONS_DIR = orig_solutions
