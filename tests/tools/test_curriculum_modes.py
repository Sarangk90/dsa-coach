"""Tests for cross-mode curriculum navigation and seamless spaced repetition.

Covers the neetcode_150 mode becoming selectable end-to-end:
- lookup helpers resolve neetcode-only problems
- pattern totals are mode-aware
- active curriculum mode persists in session metadata
- start_quest honors the active mode
- completions/reviews carry across modes (global by quest_id)
"""

from __future__ import annotations

from pathlib import Path

import pytest
import pytest_asyncio

from dsa_coach.curriculum import (
    CURRICULUM_MODES,
    SELECTABLE_CURRICULUM_MODES,
    get_curriculum_data,
    load_all_problems,
)
from dsa_coach.storage.db import Database
from dsa_coach.tools.consolidated import (
    complete_quest,
    record_review,
    review_code,
    set_curriculum_mode,
    start_quest,
)
from dsa_coach.tools.quest_helpers import (
    _count_total_quests_for_pattern,
    _find_quest,
    _get_active_mode,
)
from dsa_coach.tools.registry import ToolRegistry
from tests.attempt_helpers import prove

# A problem that exists ONLY in neetcode_150 (additive), never in fast_track.
NEETCODE_ONLY_QUEST = "greedy_gas_station"
NEETCODE_ONLY_PATTERN = "greedy"
# A problem that exists in fast_track (breadth).
FAST_TRACK_QUEST = "arrays_hashing_two_sum"


@pytest_asyncio.fixture
async def test_db(tmp_path: Path):
    db = Database(tmp_path / "test.db")
    await db.connect()
    yield db
    await db.close()


def test_find_quest_resolves_neetcode_only_problem():
    """A neetcode-only problem must resolve via the cross-mode lookup."""
    quest = _find_quest(NEETCODE_ONLY_QUEST)
    assert quest is not None
    assert quest["id"] == NEETCODE_ONLY_QUEST
    assert quest["pattern_id"] == NEETCODE_ONLY_PATTERN


def test_count_total_quests_is_mode_aware_and_no_regression():
    """neetcode-only patterns count their problems; fast_track patterns unchanged."""
    # neetcode-only pattern resolves regardless of preferred mode
    assert _count_total_quests_for_pattern(NEETCODE_ONLY_PATTERN) > 0
    # fast_track pattern keeps its fast_track count when fast_track preferred
    ft_total = _count_total_quests_for_pattern("arrays_hashing", "fast_track")
    assert ft_total == 6


@pytest.mark.asyncio
async def test_active_mode_defaults_to_fast_track(test_db: Database):
    assert await _get_active_mode(test_db, "u1") == "fast_track"


@pytest.mark.asyncio
async def test_set_curriculum_mode_persists_and_validates(test_db: Database):
    user_id = "u1"
    await test_db.create_session(user_id=user_id, session_type="general")

    ok = await set_curriculum_mode(db=test_db, mode="neetcode_150", user_id=user_id)
    assert ok.success
    assert await _get_active_mode(test_db, user_id) == "neetcode_150"

    bad = await set_curriculum_mode(db=test_db, mode="not_a_mode", user_id=user_id)
    assert bad.success is False
    # unchanged after invalid switch
    assert await _get_active_mode(test_db, user_id) == "neetcode_150"


@pytest.mark.asyncio
async def test_start_quest_explicit_mode_assigns_neetcode_problem(test_db: Database):
    user_id = "u1"
    result = await start_quest(
        db=test_db,
        mode="neetcode_150",
        user_id=user_id,
    )
    assert result.success
    assigned = result.data["quest_id"]
    # The assigned quest must be resolvable in neetcode_150 and not be a
    # fast_track breadth-only problem.
    from dsa_coach.curriculum import get_problem_by_id

    assert get_problem_by_id(assigned, "neetcode_150") is not None


@pytest.mark.asyncio
async def test_start_quest_honors_persisted_active_mode(test_db: Database):
    user_id = "u1"
    await test_db.create_session(user_id=user_id, session_type="general")
    await set_curriculum_mode(db=test_db, mode="neetcode_150", user_id=user_id)

    # No explicit mode arg -> should read persisted active mode
    result = await start_quest(db=test_db, user_id=user_id)
    assert result.success
    from dsa_coach.curriculum import get_problem_by_id

    assert get_problem_by_id(result.data["quest_id"], "neetcode_150") is not None


@pytest.mark.asyncio
async def test_cross_mode_review_is_seamless(test_db: Database):
    """Completing a neetcode quest records a global completion + review works."""
    user_id = "u1"
    await test_db.create_session(user_id=user_id, session_type="general")
    await set_curriculum_mode(db=test_db, mode="neetcode_150", user_id=user_id)

    started = await start_quest(
        db=test_db, quest_id=NEETCODE_ONLY_QUEST, user_id=user_id
    )
    assert started.success

    await prove(test_db, NEETCODE_ONLY_QUEST, user_id=user_id)
    done = await complete_quest(db=test_db, user_id=user_id)
    assert done.success
    assert done.data["quest_id"] == NEETCODE_ONLY_QUEST

    # Global completion exists regardless of mode
    completion = await test_db.get_quest_completion(user_id, NEETCODE_ONLY_QUEST)
    assert completion is not None
    assert completion.pattern_id == NEETCODE_ONLY_PATTERN

    # Review machinery accepts the neetcode quest by global id
    await prove(test_db, NEETCODE_ONLY_QUEST, user_id=user_id)
    reviewed = await record_review(
        db=test_db, quest_id=NEETCODE_ONLY_QUEST, success=True, user_id=user_id
    )
    assert reviewed.success


def test_the_coach_is_offered_only_tracks_that_have_problems():
    tools = {t["name"]: t["input_schema"] for t in ToolRegistry().to_anthropic_tools()}
    tracks = ["fast_track", "neetcode_150"]
    for name in ("list_patterns", "get_pattern_details"):
        assert tools[name]["properties"]["mode"]["enum"] == tracks, name
    assert set(get_curriculum_data()["curriculum"]) == set(CURRICULUM_MODES)
    assert tracks == CURRICULUM_MODES and set(tracks) == SELECTABLE_CURRICULUM_MODES
    for track in tracks:
        assert load_all_problems(track)


def test_the_curriculum_file_holds_only_the_curriculum():
    """The repository is public, so it must not hold a learner's profile."""
    data = get_curriculum_data()
    assert set(data) == {"metadata", "curriculum"}
    assert "user_profile" not in data["metadata"]


def test_the_coach_is_not_offered_templates_or_hints_that_do_not_exist():
    tools = {t["name"]: t for t in ToolRegistry().to_anthropic_tools()}
    solution = tools["manage_solution"]
    assert solution["input_schema"]["properties"]["action"]["enum"] == [
        "create",
        "read",
        "list",
    ]
    assert "template" not in str(solution)


@pytest.mark.asyncio
async def test_a_code_review_has_no_empty_hints(test_db):
    res = await review_code(db=test_db, code="x = 1", quest_id="arrays_hashing_two_sum")
    assert res.success and "hints" not in res.data
