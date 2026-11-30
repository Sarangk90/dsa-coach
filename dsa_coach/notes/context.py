"""Pattern-specific DB enrichment for note generation.

Pulls only data tagged to the given pattern_id — no cross-pattern leakage.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from dsa_coach.storage.sync import SyncDatabase


def load_pattern_learning_context(
    db: SyncDatabase, user_id: str, pattern_id: str
) -> dict:
    """Return structured learning facts for one pattern only."""
    concepts = db.get_pattern_concepts(user_id, pattern_id)
    mistakes = db.get_pattern_mistakes(user_id, pattern_id)
    teaching = db.get_teaching_history(user_id, pattern_id)

    return {
        "solid_concepts": [c.concept for c in concepts if c.understood],
        "shaky_concepts": [c.concept for c in concepts if not c.understood],
        "mistakes": [
            {
                "type": m["mistake_type"],
                "description": m["description"],
                "lesson": m["lesson_learned"],
                "recurrence": m["recurrence_count"],
            }
            for m in mistakes
        ],
        "teaching_history": [
            {"concept": t["concept"], "times": t["explanation_count"]} for t in teaching
        ],
    }
