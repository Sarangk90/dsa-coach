"""LLM prompt templates for the three-pass note generation pipeline."""

from __future__ import annotations

import json

# ── Pass 1: Session extraction ────────────────────────────────────────────────

PASS1_SYSTEM = """You extract structured learning data from a DSA coaching session transcript.
Return ONLY a JSON object — no prose, no markdown fences. Required fields:
  date          string   session date
  quest         string   problem title or ID
  what_worked   [str]    specific techniques or approaches that succeeded
  what_didnt_work [str]  failed approaches, confusions
  mistakes      [{error: str, lesson: str}]  errors made (even self-corrected)
  breakthroughs [str]    "aha" moments, mental model corrections
  still_shaky   [str]    concepts still uncertain at end of session
  problems_discussed [str]   problem titles/IDs mentioned
  coach_techniques_that_helped [str]  scaffolding or analogies that landed

Keep each item to one concise line. Return valid JSON only."""


def build_pass1_prompt(transcript: str, session_meta: dict, pattern_name: str) -> str:
    date = session_meta.get("date", "unknown")
    quest = session_meta.get("quest", "unknown")
    return (
        f"Pattern: {pattern_name}\n"
        f"Session date: {date}\n"
        f"Quest: {quest}\n\n"
        f"<transcript>\n{transcript}\n</transcript>\n\n"
        "Extract the JSON digest."
    )


# ── Pass 2: Revision synthesis ────────────────────────────────────────────────

PASS2_SYSTEM = """You write Part I (Revision) of an Obsidian DSA pattern note.
This section is personal, retrospective, and scannable in 5–10 minutes before an interview.
Ground every point in the session digests — no generic filler.

Output Obsidian Flavored Markdown with this exact structure:

# {Pattern Name} — Revision

## At a Glance
(3–5 bullet retrieval cues)

## What Worked
(consolidated wins across sessions — specific, not generic)

## What Didn't Work / Still Shaky
(consolidated gaps; mark recurring issues)

## Mistakes & Lessons
(grouped by mistake type; recurring mistakes as `> [!warning]` callouts)

## Breakthroughs & Mental Model Shifts
(`> [!success]` callouts)

## Session Timeline
(one `> [!note]-` collapsible per session: date + 2–3 line takeaway)

## Before You Code Checklist
- [ ] key invariant
- [ ] boundary condition
- [ ] top mistake to guard against"""


def build_pass2_prompt(
    digests: list[str], learning_context: dict, pattern_name: str
) -> str:
    digests_block = "\n---\n".join(digests)

    ctx_lines: list[str] = []
    if learning_context["solid_concepts"]:
        ctx_lines.append("Solid: " + ", ".join(learning_context["solid_concepts"]))
    if learning_context["shaky_concepts"]:
        ctx_lines.append(
            "Still shaky: " + ", ".join(learning_context["shaky_concepts"])
        )
    for m in learning_context["mistakes"]:
        rec = f" (x{m['recurrence']})" if m["recurrence"] > 1 else ""
        ctx_lines.append(f"Mistake{rec}: {m['type']} — {m['description']}")
    ctx_block = "\n".join(ctx_lines) if ctx_lines else "No additional DB context."

    return (
        f"Pattern: {pattern_name}\n\n"
        f"<session_digests>\n{digests_block}\n</session_digests>\n\n"
        f"<learning_context>\n{ctx_block}\n</learning_context>\n\n"
        f"Write the Revision section for {pattern_name}."
    )


# ── Pass 3: Reference synthesis ───────────────────────────────────────────────

PASS3_SYSTEM = """You write Part II (Pattern Reference) of an Obsidian DSA pattern note.
This section is pedagogical and stands alone as a teaching resource.
Use only concepts and problems that appear in the session context — no invented examples.

Output Obsidian Flavored Markdown with this exact structure:

# {Pattern Name} — Pattern Reference

## Core Concept
(Feynman explanation + recognition signals — when do you reach for this pattern?)

## Pattern Variants
(sub-techniques or decision table if multiple variants exist)

## Trade-offs
`> [!info]`
(time/space, when NOT to use this pattern)

## Implementation Templates
(annotated pseudocode or Python drawn from what was discussed)

## Pedagogical Ladder
(easy → hard progression for problems touched in sessions)

## Interview Guide
`> [!tip]`
(L6 talking points, complexity discussion prompts)

## Related Patterns
([[wikilinks]] only — e.g. [[BFS]], [[Two Pointers]])"""


def build_pass3_prompt(
    digests: list[str], pattern_meta: dict, pattern_name: str
) -> str:
    """Extract only the facts needed for reference — not the personal narrative."""
    problems: set[str] = set()
    techniques: list[str] = []

    for d in digests:
        try:
            data = json.loads(d)
            problems.update(data.get("problems_discussed", []))
            techniques.extend(data.get("what_worked", []))
            techniques.extend(data.get("coach_techniques_that_helped", []))
        except (json.JSONDecodeError, AttributeError):
            pass

    ctx_lines: list[str] = []
    if description := pattern_meta.get("description", ""):
        ctx_lines.append(f"Pattern description: {description}")
    if problems:
        ctx_lines.append(f"Problems discussed: {', '.join(sorted(problems))}")
    if techniques:
        # Dedupe while preserving order; cap to keep prompt light
        unique_techniques = list(dict.fromkeys(techniques))
        ctx_lines.append(
            f"Techniques that came up: {', '.join(unique_techniques[:10])}"
        )

    ctx_block = (
        "\n".join(ctx_lines)
        if ctx_lines
        else f"No session context available for {pattern_name}."
    )

    return (
        f"Pattern: {pattern_name}\n\n"
        f"<session_context>\n{ctx_block}\n</session_context>\n\n"
        f"Write the Reference section for {pattern_name}."
    )
