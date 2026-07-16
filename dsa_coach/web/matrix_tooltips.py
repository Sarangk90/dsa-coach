"""HTML tooltip builders for the Practice Matrix's hover-to-reveal mistakes/notes.

Pure string-building functions — no ``streamlit`` calls, no I/O. See
docs/superpowers/specs/2026-07-06-matrix-mistake-hover-design.md for the full design,
including why the recurrence count below is worded as pattern-scoped rather than
problem-scoped, and why free-text fields are HTML-escaped.
"""

from __future__ import annotations

import html


def mistake_lines_html(mistakes: list[dict]) -> str:
    """Render each trimmed mistake dict as one tooltip line: ``[type] description``.

    Free-text fields are HTML-escaped: real mistake descriptions in this project
    already contain literal ``<``/``>`` characters (e.g. code snippets like
    ``"r+i < rows"``), which would otherwise be parsed as HTML tags inside the
    surrounding ``unsafe_allow_html`` markup and corrupt the tooltip.
    """
    lines = []
    for m in mistakes:
        mtype = html.escape(m["mistake_type"])
        desc = html.escape(m["description"])
        line = f"[{mtype}] {desc}"
        if m.get("lesson_learned"):
            lesson = html.escape(m["lesson_learned"])
            line += f'<br><span class="dsa-tt-lesson">\u2192 {lesson}</span>'
        if m.get("recurrence_count", 1) > 1:
            # Pattern-scoped, not problem-scoped: the `mistakes` table dedups by
            # (pattern_id, mistake_type), not quest_id, so this count can include
            # occurrences on other problems in the same pattern. See design doc §2.
            line += f" <i>(flagged {m['recurrence_count']}x in this pattern)</i>"
        lines.append(f"<div>{line}</div>")
    return "".join(lines)


def event_cell_tooltip_html(event: dict, mistakes: list[dict]) -> str:
    """Tooltip content for one event-cell: that day's facts + this problem's mistakes."""
    icon = "\u2705" if event["success"] else "\u274c"
    label = "Solve" if event["event_type"] == "solve" else "Review"
    header = f"<div><b>{label}</b> {icon}</div>"
    # hints_used is NOT NULL DEFAULT 0 in the schema, so 0 is a real "clean run"
    # signal and is always shown; time_minutes is frequently NULL and only shown
    # when present.
    hints_line = f"<div>Hints used: {event['hints_used']}</div>"
    time_line = (
        f"<div>Time: {event['time_minutes']}m</div>"
        if event.get("time_minutes") is not None
        else ""
    )
    mistake_lines = mistake_lines_html(mistakes)
    mistake_block = (
        f'<div class="dsa-tt-mistake"><b>Mistakes</b></div>{mistake_lines}'
        if mistake_lines
        else ""
    )
    return f'<span class="dsa-tt-box">{header}{hints_line}{time_line}{mistake_block}</span>'


def pattern_tooltip_html(pat: dict) -> str:
    """Tooltip content for a pattern header: pattern-wide mistakes, struggling
    concepts, and concept notes. Returns "" when there's nothing to show, so the
    caller can skip wrapping the header in a hover trigger entirely.
    """
    sections: list[str] = []

    mistake_lines = mistake_lines_html(pat.get("mistakes", []))
    if mistake_lines:
        sections.append(f"<div><b>Mistakes</b></div>{mistake_lines}")

    struggling = pat.get("struggling_concepts", [])
    if struggling:
        lines = []
        for c in struggling:
            concept = html.escape(c["concept"])
            why = (
                f"explained {c.get('explanation_count', 2)}x"
                if c.get("source") == "multiple_explanations"
                else "not yet understood"
            )
            lines.append(f"<div>{concept} \u2014 <i>{why}</i></div>")
        sections.append(
            '<div class="dsa-tt-mistake"><b>Struggling concepts</b></div>'
            + "".join(lines)
        )

    notes = pat.get("concept_notes", [])
    if notes:
        lines = []
        for c in notes:
            icon = "\u2705" if c["understood"] else "\u26a0\ufe0f"
            concept = html.escape(c["concept"])
            note_text = html.escape(c["notes"])
            lines.append(f"<div>{icon} <b>{concept}</b>: {note_text}</div>")
        extra = pat.get("concept_notes_total", len(notes)) - len(notes)
        if extra > 0:
            lines.append(f"<div><i>+{extra} more</i></div>")
        sections.append(
            '<div class="dsa-tt-mistake"><b>Concept notes</b></div>' + "".join(lines)
        )

    if not sections:
        return ""
    return f'<span class="dsa-tt-box">{"".join(sections)}</span>'


TOOLTIP_CSS = """<style>
.dsa-tt { position: relative; cursor: help; }
.dsa-tt .dsa-tt-box {
    visibility: hidden;
    opacity: 0;
    position: absolute;
    /* Touches the trigger with no gap (was 125%, leaving a dead zone the mouse had
       to cross without hovering either element, dropping the hover state). */
    top: 100%;
    left: 0;
    z-index: 50;
    width: 260px;
    max-width: 60vw;
    max-height: 320px;
    overflow-y: auto;
    background: #1c1f26;
    color: #e8e8e8;
    border: 1px solid #3a3f4a;
    border-radius: 6px;
    padding: 8px 10px;
    font-size: 0.72rem;
    line-height: 1.45;
    text-align: left;
    white-space: normal;
    box-shadow: 0 2px 10px rgba(0,0,0,0.35);
    transition: opacity 0.12s ease;
}
/* No `pointer-events: none` here on purpose: the box must be able to receive
   hover itself (`.dsa-tt-box:hover`) so moving the mouse from the trigger glyph
   into a long tooltip to read or scroll it doesn't immediately hide it. */
.dsa-tt:hover .dsa-tt-box,
.dsa-tt-box:hover,
.dsa-tt:focus .dsa-tt-box { visibility: visible; opacity: 1; }
.dsa-tt-box b { color: #fff; }
.dsa-tt-mistake { margin-top: 4px; padding-top: 4px; border-top: 1px solid rgba(255,255,255,0.15); }
.dsa-tt-lesson { color: #b8d9ff; }
</style>
"""
