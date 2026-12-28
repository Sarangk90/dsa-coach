import os
import shutil
import sys

import pytest

from dsa_coach import paths

# The user's own files. Read before any test can patch ``paths``.
REAL_SOLUTIONS_DIR = str(paths.SOLUTIONS_DIR)

_WRITE_FLAGS = os.O_WRONLY | os.O_RDWR | os.O_CREAT
_blocked_writes: list[str] = []


def _block_real_solutions_writes(event: str, args: tuple) -> None:
    """Audit hook: stop this process from changing the real ``solutions/`` folder.

    It sees only this process, so a studio that runs at the same time cannot
    make a test fail. Code in a subprocess is not covered.
    """
    if event == "open":
        targets = args[:1] if args[2] & _WRITE_FLAGS else ()
    elif event == "os.rename":  # also os.replace
        targets = args[:2]
    elif event in ("os.mkdir", "os.remove", "os.rmdir"):
        targets = args[:1]
    else:
        return

    for target in targets:
        if not isinstance(target, (str, bytes, os.PathLike)):
            continue  # an open file descriptor
        path = os.path.abspath(os.fsdecode(target))
        if path == REAL_SOLUTIONS_DIR or path.startswith(REAL_SOLUTIONS_DIR + os.sep):
            _blocked_writes.append(f"{event} {path}")
            raise PermissionError(f"Test tried to change the real solutions: {path}")


sys.addaudithook(_block_real_solutions_writes)


@pytest.fixture(autouse=True)
def blocked_solution_writes():
    """Fail a test that tries to change the real ``solutions/`` folder.

    The check is needed as well as the hook, because the agent turns tool
    exceptions into results.
    """
    yield _blocked_writes
    blocked = _blocked_writes.copy()
    _blocked_writes.clear()
    assert not blocked, f"Test tried to change the real solutions/: {blocked}"


@pytest.fixture(autouse=True)
def _default_solutions_in_tmp(tmp_path, monkeypatch):
    """Send starter files to a temporary folder when a test names no folder."""
    monkeypatch.setattr(paths, "SOLUTIONS_DIR", tmp_path / "solutions")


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


# =============================================================================
# AGENT TEST HARNESS FIXTURES
# =============================================================================


@pytest.fixture
async def coach_harness(tmp_path):
    """
    Async fixture that provides an initialized CoachTestHarness.

    The harness uses an isolated temp database and is automatically
    cleaned up after the test.

    Usage:
        async def test_something(coach_harness):
            response = await coach_harness.send("Hello!")
            assert "hello" in response.content.lower()
    """
    from tests.harness import CoachTestHarness

    db_path = tmp_path / "test_coach.db"
    harness = CoachTestHarness(db_path=db_path)
    await harness.setup()

    yield harness

    await harness.cleanup()


@pytest.fixture
async def hydrated_harness(tmp_path):
    """
    Async fixture that provides a CoachTestHarness pre-populated with test data.

    Includes:
    - User profile with some progress
    - Pattern progress at various levels
    - Completed quests
    - Some mistakes and milestones

    Usage:
        async def test_progress(hydrated_harness):
            patterns = await hydrated_harness.inspect_patterns()
            assert len(patterns) > 0
    """
    from tests.harness import CoachTestHarness

    db_path = tmp_path / "test_coach.db"
    harness = CoachTestHarness(db_path=db_path, auto_hydrate=True)
    await harness.setup()

    yield harness

    await harness.cleanup()


@pytest.fixture
def sync_coach_harness(tmp_path):
    """
    Synchronous fixture that provides a SyncCoachTestHarness.

    Useful for tests that don't want to deal with async.

    Usage:
        def test_something(sync_coach_harness):
            response = sync_coach_harness.send("Hello!")
            assert "hello" in response.content.lower()
    """
    from tests.harness.coach_harness import SyncCoachTestHarness

    db_path = tmp_path / "test_coach.db"
    harness = SyncCoachTestHarness(db_path=db_path)
    harness.__enter__()

    yield harness

    harness.__exit__(None, None, None)
