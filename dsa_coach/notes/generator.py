"""Three-pass LLM pipeline: session extract → revision → reference → assembled note."""

from __future__ import annotations

from pathlib import Path

from dsa_coach.ai.client import get_ai_response_with_usage
from dsa_coach.notes.prompts import (
    PASS1_SYSTEM,
    PASS2_SYSTEM,
    PASS3_SYSTEM,
    build_pass1_prompt,
    build_pass2_prompt,
    build_pass3_prompt,
)


def extract_session_digest(
    transcript: str,
    session_meta: dict,
    pattern_name: str,
) -> tuple[str, int, int]:
    """Pass 1: extract structured JSON digest from one session transcript.

    Returns (digest_json_str, input_tokens, output_tokens).
    """
    prompt = build_pass1_prompt(transcript, session_meta, pattern_name)
    text, inp, out = get_ai_response_with_usage(prompt, PASS1_SYSTEM, max_tokens=800)
    return text, inp, out


def synthesize_revision_section(
    digests: list[str],
    learning_context: dict,
    pattern_name: str,
) -> tuple[str, int, int]:
    """Pass 2: merge session digests + DB context into OFM Revision section.

    Returns (markdown_str, input_tokens, output_tokens).
    """
    prompt = build_pass2_prompt(digests, learning_context, pattern_name)
    text, inp, out = get_ai_response_with_usage(prompt, PASS2_SYSTEM, max_tokens=2000)
    return text, inp, out


def synthesize_reference_section(
    digests: list[str],
    pattern_meta: dict,
    pattern_name: str,
) -> tuple[str, int, int]:
    """Pass 3: generate pedagogical Reference section from extracted facts only.

    Returns (markdown_str, input_tokens, output_tokens).
    """
    prompt = build_pass3_prompt(digests, pattern_meta, pattern_name)
    text, inp, out = get_ai_response_with_usage(prompt, PASS3_SYSTEM, max_tokens=2000)
    return text, inp, out


def assemble_pattern_note(frontmatter: str, revision: str, reference: str) -> str:
    return f"{frontmatter}\n\n{revision}\n\n---\n\n{reference}"


def build_frontmatter(
    pattern_id: str,
    pattern_name: str,
    source_session_count: int,
    date: str,
) -> str:
    return (
        "---\n"
        f"title: {pattern_name}\n"
        f"aliases:\n  - {pattern_name.lower()}\n"
        f"tags:\n  - dsa/pattern\n  - dsa/pattern/{pattern_id}\n  - dsa/revision\n"
        f"date: {date}\n"
        f"pattern_id: {pattern_id}\n"
        f"source_sessions: {source_session_count}\n"
        f"generated_by: dsa-coach\n"
        "---"
    )


def pattern_note_filename(pattern_id: str) -> str:
    return pattern_id.replace("_", " ").title() + ".md"


def write_pattern_note(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
