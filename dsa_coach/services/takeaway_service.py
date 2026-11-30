"""Idempotent session takeaway distillation into ``pattern_takeaways``."""

from __future__ import annotations

import asyncio
import json
import re
from typing import Any

from dsa_coach.ai.client import check_ai_available, get_ai_response
from dsa_coach.storage.db import Database
from dsa_coach.storage.models import Message

_DISTILL_SYSTEM_PROMPT = (
    "You distill a DSA coaching transcript into 1-2 crisp, durable mental-model takeaways "
    "and optional pitfalls for future spaced-repetition review. "
    'Respond ONLY with valid JSON: {"items": [{"takeaway": "...", "pitfall": "... or null"}]}. '
    "Keep each takeaway under 160 characters and concrete (invariants, trigger signals, edge cases)."
)


def _heuristic_extract(messages: list[Message]) -> list[dict[str, str | None]]:
    """Deterministic fallback extractor when offline or LLM response isn't JSON."""
    assistant_texts = [
        m.content.strip()
        for m in messages
        if m.role == "assistant" and m.content.strip()
    ]
    user_texts = [
        m.content.strip() for m in messages if m.role == "user" and m.content.strip()
    ]
    if not assistant_texts and not user_texts:
        return []

    takeaway: str | None = None
    pitfall: str | None = None

    for text in reversed(assistant_texts):
        sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if s.strip()]
        for sent in sentences:
            low = sent.lower()
            if pitfall is None and any(
                kw in low
                for kw in ("pitfall", "mistake", "watch out", "forget", "trap", "bug")
            ):
                pitfall = sent[:220]
            elif takeaway is None and any(
                kw in low
                for kw in (
                    "invariant",
                    "key",
                    "remember",
                    "pattern",
                    "o(",
                    "shrink",
                    "expand",
                )
            ):
                takeaway = sent[:220]

    if takeaway is None and assistant_texts:
        first_sentence = re.split(r"(?<=[.!?])\s+", assistant_texts[-1])[0].strip()
        takeaway = first_sentence[:220]

    if pitfall is None:
        for ut in user_texts:
            low = ut.lower()
            if any(
                kw in low for kw in ("forgot", "forgetting", "mistake", "bug", "stuck")
            ):
                pitfall = ut[:220]
                break

    return [{"takeaway": takeaway, "pitfall": pitfall}] if takeaway else []


def _parse_llm_items(raw: str) -> list[dict[str, str | None]]:
    """Extract JSON items array from an LLM response defensively."""
    match = re.search(r"\{.*\}", raw, re.DOTALL)
    if not match:
        return []
    try:
        parsed = json.loads(match.group(0))
    except json.JSONDecodeError:
        return []
    items = parsed.get("items")
    if not isinstance(items, list):
        return []
    cleaned: list[dict[str, str | None]] = []
    for item in items[:2]:
        if not isinstance(item, dict):
            continue
        tk = str(item.get("takeaway") or "").strip()
        if not tk:
            continue
        pf_raw = item.get("pitfall")
        pf = str(pf_raw).strip() if pf_raw else None
        cleaned.append({"takeaway": tk[:240], "pitfall": pf[:240] if pf else None})
    return cleaned


async def extract_session_takeaways(
    db: Database,
    user_id: str,
    session_id: str,
    *,
    use_llm: bool = True,
) -> dict[str, Any]:
    """Extract and persist 1-2 takeaways for a session, guarded for idempotency."""
    session = await db.get_session(session_id)
    if session is None:
        return {"session_id": session_id, "extracted": False, "takeaways": []}

    if (session.metadata or {}).get("takeaway_extracted"):
        existing = await db.get_pattern_takeaways(
            user_id, pattern_id=session.current_pattern
        )
        session_items = [t for t in existing if t.session_id == session_id]
        return {
            "session_id": session_id,
            "extracted": False,
            "takeaways": [
                {
                    "id": t.id,
                    "pattern_id": t.pattern_id,
                    "takeaway": t.takeaway,
                    "pitfall": t.pitfall,
                }
                for t in session_items
            ],
        }

    messages = await db.get_messages(session_id, limit=80)
    dialogue = [m for m in messages if m.role in ("user", "assistant")]
    if len(dialogue) < 2:
        await db.update_session_metadata(session_id, {"takeaway_extracted": True})
        return {"session_id": session_id, "extracted": False, "takeaways": []}

    pattern_id = session.current_pattern or "general"
    extracted_items: list[dict[str, str | None]] = []

    if use_llm and check_ai_available()[0]:
        transcript = "\n".join(
            f"{m.role.upper()}: {m.content[:600]}" for m in dialogue[-12:]
        )
        try:
            raw = await asyncio.to_thread(
                get_ai_response,
                user_message=f"Pattern: {pattern_id}\n\nTranscript:\n{transcript}",
                system_prompt=_DISTILL_SYSTEM_PROMPT,
                max_tokens=400,
            )
            extracted_items = _parse_llm_items(raw)
        except Exception:
            extracted_items = []

    if not extracted_items:
        extracted_items = _heuristic_extract(dialogue)

    saved_out: list[dict[str, Any]] = []
    for item in extracted_items[:2]:
        tk_text = item.get("takeaway")
        if not tk_text:
            continue
        saved = await db.add_pattern_takeaway(
            user_id=user_id,
            pattern_id=pattern_id,
            takeaway=tk_text,
            pitfall=item.get("pitfall"),
            session_id=session_id,
        )
        saved_out.append(
            {
                "id": saved.id,
                "pattern_id": saved.pattern_id,
                "takeaway": saved.takeaway,
                "pitfall": saved.pitfall,
            }
        )

    await db.update_session_metadata(session_id, {"takeaway_extracted": True})
    return {
        "session_id": session_id,
        "extracted": bool(saved_out),
        "takeaways": saved_out,
    }
