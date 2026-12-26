"""A running studio with three problems that were solved two days ago."""

from datetime import datetime, timedelta

import httpx
import pytest

from dsa_coach.api.app import create_app
from dsa_coach.storage.models import QuestCompletion


@pytest.fixture
async def studio(tmp_path):
    app = create_app(
        db_path=tmp_path / "practice.db",
        solutions_dir=tmp_path / "solutions",
        csrf_token="tok",
        allow_test_host=True,
    )
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://127.0.0.1:8000/api/",
            headers={"X-Coach-Token": "tok"},
        ) as c,
    ):
        db = app.state.coach.db
        old = datetime.now() - timedelta(days=2)
        for q in [
            "arrays_hashing_two_sum",
            "arrays_hashing_group_anagrams",
            "design_lru_cache",
        ]:
            await db.upsert_quest_completion(
                QuestCompletion(
                    id=q,
                    quest_id=q,
                    pattern_id=q.rsplit("_", 1)[0],
                    completed_at=old,
                    last_reviewed=old,
                    next_review_in=1,
                )
            )
        yield c, db
