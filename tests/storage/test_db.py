"""Tests for database operations."""

import tempfile
from datetime import date
from pathlib import Path

import pytest
import pytest_asyncio

from dsa_coach.storage.db import Database
from dsa_coach.storage.models import PatternProgress, QuestCompletion


@pytest_asyncio.fixture
async def test_db():
    """Create a temporary database for testing."""
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        db_path = Path(f.name)

    db = Database(db_path)
    await db.connect()

    yield db

    await db.close()
    db_path.unlink(missing_ok=True)


@pytest.mark.asyncio
async def test_create_session(test_db):
    """Test creating a new session."""
    session = await test_db.create_session(
        user_id="test_user",
        session_type="practice",
        current_pattern="sliding_window",
    )

    assert session.id is not None
    assert session.user_id == "test_user"
    assert session.session_type == "practice"
    assert session.current_pattern == "sliding_window"


@pytest.mark.asyncio
async def test_get_session(test_db):
    """Test retrieving a session."""
    created = await test_db.create_session(user_id="test_user")

    retrieved = await test_db.get_session(created.id)

    assert retrieved is not None
    assert retrieved.id == created.id


@pytest.mark.asyncio
async def test_get_latest_session(test_db):
    """Test getting the most recent session."""
    await test_db.create_session(user_id="test_user", session_type="old")
    await test_db.create_session(user_id="test_user", session_type="new")

    retrieved = await test_db.get_latest_session("test_user")

    assert retrieved is not None
    assert retrieved.session_type == "new"


@pytest.mark.asyncio
async def test_add_message(test_db):
    """Test adding messages to a session."""
    session = await test_db.create_session()

    msg = await test_db.add_message(
        session_id=session.id,
        role="user",
        content="Hello, coach!",
    )

    assert msg.id is not None
    assert msg.role == "user"
    assert msg.content == "Hello, coach!"


@pytest.mark.asyncio
async def test_get_messages(test_db):
    """Test retrieving messages for a session."""
    session = await test_db.create_session()

    await test_db.add_message(session.id, "user", "First")
    await test_db.add_message(session.id, "assistant", "Second")
    await test_db.add_message(session.id, "user", "Third")

    messages = await test_db.get_messages(session.id)

    assert len(messages) == 3
    assert messages[0].content == "First"
    assert messages[1].content == "Second"
    assert messages[2].content == "Third"


@pytest.mark.asyncio
async def test_user_profile_create_on_get(test_db):
    """Test that profile is created if it doesn't exist."""
    profile = await test_db.get_or_create_profile("new_user")

    assert profile.id == "new_user"
    assert profile.quests_completed == 0
    assert profile.name == "DSA Learner"


@pytest.mark.asyncio
async def test_pattern_progress(test_db):
    """Test pattern progress operations."""
    pattern_progress = PatternProgress(
        id="default_sliding_window",
        user_id="default",
        pattern_id="sliding_window",
        progress=50,
        quests_completed=2,
    )

    await test_db.upsert_pattern_progress(pattern_progress)

    retrieved = await test_db.get_pattern_progress("default", "sliding_window")
    assert retrieved is not None
    assert retrieved.progress == 50
    assert retrieved.quests_completed == 2


@pytest.mark.asyncio
async def test_quest_completion(test_db):
    """Test quest completion operations."""
    completion = QuestCompletion(
        id="default_two_sum",
        user_id="default",
        quest_id="two_sum",
        pattern_id="hash_map",
        hints_used=1,
    )

    await test_db.upsert_quest_completion(completion)

    retrieved = await test_db.get_quest_completion("default", "two_sum")
    assert retrieved is not None
    assert retrieved.hints_used == 1


@pytest.mark.asyncio
async def test_a_review_keeps_the_practice_time_saved_long_ago(test_db):
    """The app no longer uses practice time, but it must not erase old values."""
    completion = QuestCompletion(id="x", quest_id="two_sum", pattern_id="hash_map")
    await test_db.upsert_quest_completion(completion)
    await test_db.conn.execute("UPDATE quest_completions SET time_minutes = 25")
    await test_db.conn.execute(
        "INSERT INTO daily_logs (id, user_id, date, time_spent_mins)"
        " VALUES (?, 'default', ?, 25)",
        (f"default_{date.today()}", date.today().isoformat()),
    )
    await test_db.conn.commit()

    completion.review_count = 1
    await test_db.upsert_quest_completion(completion)
    await test_db.upsert_daily_log("default", problems_delta=1)

    for query in (
        "SELECT time_minutes FROM quest_completions WHERE review_count = 1",
        "SELECT time_spent_mins FROM daily_logs WHERE problems_solved = 1",
    ):
        async with test_db.conn.execute(query) as cursor:
            assert [row[0] for row in await cursor.fetchall()] == [25]


@pytest.mark.asyncio
async def test_get_completed_quests(test_db):
    """Test getting all completed quests."""
    for i in range(3):
        completion = QuestCompletion(
            id=f"default_quest_{i}",
            user_id="default",
            quest_id=f"quest_{i}",
            pattern_id="test_pattern",
        )
        await test_db.upsert_quest_completion(completion)

    completions = await test_db.get_completed_quests("default")
    assert len(completions) == 3


@pytest.mark.asyncio
async def test_get_all_pattern_progress(test_db):
    """Test getting progress for all patterns."""
    for pattern in ["sliding_window", "two_pointers", "hash_map"]:
        pattern_progress = PatternProgress(
            id=f"default_{pattern}",
            user_id="default",
            pattern_id=pattern,
            progress=30,
        )
        await test_db.upsert_pattern_progress(pattern_progress)

    all_progress = await test_db.get_all_pattern_progress("default")
    assert len(all_progress) == 3


@pytest.mark.asyncio
async def test_get_messages_respects_limit_in_chronological_order(test_db):
    """get_messages(limit=N) returns the N most recent messages in ascending order."""
    session = await test_db.create_session()
    for i in range(5):
        await test_db.add_message(session.id, "user", f"msg-{i}")

    messages = await test_db.get_messages(session.id, limit=2)
    assert [m.content for m in messages] == ["msg-3", "msg-4"]


@pytest.mark.asyncio
async def test_add_milestone_is_idempotent_on_duplicate(test_db):
    """Inserting the same milestone twice returns the original id without raising."""
    first_id = await test_db.add_milestone(
        user_id="default",
        milestone_type="pattern_mastered",
        description="Mastered Graphs!",
        pattern_id="graphs",
    )
    second_id = await test_db.add_milestone(
        user_id="default",
        milestone_type="pattern_mastered",
        description="Mastered Graphs!",
        pattern_id="graphs",
    )

    assert second_id == first_id
    recent = await test_db.get_recent_milestones("default", days=7)
    assert len(recent) == 1


@pytest.mark.asyncio
async def test_add_mistake_dedups_per_quest_and_preserves_distinct_problems(test_db):
    """Different problems with the same mistake_type in the same pattern each keep
    their own mistake row, while repeating on the same quest increments recurrence."""
    id_a = await test_db.add_mistake(
        user_id="default",
        quest_id="graphs_course_schedule",
        pattern_id="graphs",
        mistake_type="edge_case",
        description="Missed disconnected cycle",
        lesson_learned="Iterate all nodes",
    )
    id_a_repeat = await test_db.add_mistake(
        user_id="default",
        quest_id="graphs_course_schedule",
        pattern_id="graphs",
        mistake_type="edge_case",
        description="Missed disconnected cycle again",
    )
    id_b = await test_db.add_mistake(
        user_id="default",
        quest_id="graphs_clone_graph",
        pattern_id="graphs",
        mistake_type="edge_case",
        description="Missed None root",
        lesson_learned="Guard empty input",
    )

    assert id_a_repeat == id_a
    assert id_b != id_a

    pattern_mistakes = await test_db.get_pattern_mistakes("default", "graphs")
    by_quest = {m["quest_id"]: m for m in pattern_mistakes}
    assert set(by_quest) == {"graphs_course_schedule", "graphs_clone_graph"}
    assert by_quest["graphs_course_schedule"]["recurrence_count"] == 2
    assert by_quest["graphs_course_schedule"]["lesson_learned"] == "Iterate all nodes"
    assert by_quest["graphs_clone_graph"]["description"] == "Missed None root"

    recurring = await test_db.get_recurring_mistake_types("default")
    edge = next(r for r in recurring if r["type"] == "edge_case")
    assert edge["count"] == 3
