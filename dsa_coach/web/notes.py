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
