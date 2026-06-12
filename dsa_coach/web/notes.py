"""Pattern notes rendering for the Streamlit dashboard."""

from __future__ import annotations

import re
from pathlib import Path

import streamlit as st  # noqa: F401

# ── callout style map ─────────────────────────────────────────────────────────
_CALLOUT_STYLES: dict[str, tuple[str, str, str]] = {
    "warning": ("⚠️", "#f59e0b", "#fffbeb"),
    "success": ("✅", "#10b981", "#f0fdf4"),
    "note": ("ℹ️", "#3b82f6", "#eff6ff"),
    "info": ("ℹ️", "#3b82f6", "#eff6ff"),
}
_DEFAULT_STYLE: tuple[str, str, str] = ("📌", "#6b7280", "#f9fafb")

_CALLOUT_START = re.compile(r"^> \[!(\w+)-?\][ ]?(.*)$")
_CONT_LINE = re.compile(r"^> ?(.*)$")
_FRONTMATTER = re.compile(r"^---\n.*?\n---\n?", re.DOTALL)


def _parse_frontmatter(content: str) -> dict[str, str | int]:
    m = re.match(r"^---\n(.*?)\n---", content, re.DOTALL)
    if not m:
        return {}
    result: dict[str, str | int] = {}
    for line in m.group(1).splitlines():
        if ":" in line:
            key, _, val = line.partition(":")
            val = val.strip()
            try:
                result[key.strip()] = int(val)
            except ValueError:
                result[key.strip()] = val
    return result


def load_notes_index(notes_dir: Path) -> list[dict]:
    """Return sorted list of available notes with metadata parsed from frontmatter."""
    if not notes_dir.exists():
        return []
    entries = []
    for path in notes_dir.glob("*.md"):
        meta = _parse_frontmatter(path.read_text(encoding="utf-8"))
        raw_sessions = meta.get("source_sessions", 0)
        entries.append(
            {
                "display_name": str(meta.get("title", path.stem)),
                "path": path,
                "date": str(meta.get("date", "—")),
                "source_sessions": raw_sessions if isinstance(raw_sessions, int) else 0,
            }
        )
    return sorted(entries, key=lambda e: e["display_name"])


def _callout_html(ctype: str, title: str, body_lines: list[str]) -> str:
    icon, border, bg = _CALLOUT_STYLES.get(ctype.lower(), _DEFAULT_STYLE)
    header = f"{icon} {title}" if title else icon
    body_html = "<br>".join(line for line in body_lines if line)
    inner = f"<strong>{header}</strong>"
    if body_html:
        inner += f"<br>{body_html}"
    return (
        f'<div style="border-left:4px solid {border};background:{bg};'
        f'padding:0.5rem 0.75rem;margin:0.5rem 0;border-radius:0 4px 4px 0">'
        f"{inner}</div>"
    )


def transform_obsidian_markdown(content: str) -> str:
    """Strip YAML frontmatter and convert Obsidian callouts to styled HTML divs."""
    content = _FRONTMATTER.sub("", content, count=1)

    lines = content.split("\n")
    result: list[str] = []
    i = 0
    while i < len(lines):
        m = _CALLOUT_START.match(lines[i])
        if m:
            ctype, title = m.group(1), m.group(2).strip()
            # Remove leading dash from foldable callouts (e.g., "- Title" -> "Title")
            if title.startswith("- "):
                title = title[2:]
            body: list[str] = []
            i += 1
            while i < len(lines) and lines[i].startswith(">"):
                cont = _CONT_LINE.match(lines[i])
                if cont:
                    body.append(cont.group(1))
                i += 1
            result.append(_callout_html(ctype, title, body))
        else:
            result.append(lines[i])
            i += 1
    return "\n".join(result)


def render_pattern_note(path: Path) -> None:
    """Render a pattern note file in the current Streamlit context."""
    try:
        raw = path.read_text(encoding="utf-8")
    except OSError:
        st.error(f"Could not read note: {path.name}")
        return

    meta = _parse_frontmatter(raw)
    date = meta.get("date", "—")
    sessions = meta.get("source_sessions", "—")
    st.caption(f"Generated: {date} · Source sessions: {sessions}")

    body = transform_obsidian_markdown(raw)
    st.markdown(body, unsafe_allow_html=True)
