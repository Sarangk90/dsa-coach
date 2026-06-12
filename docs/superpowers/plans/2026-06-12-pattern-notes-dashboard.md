# Pattern Notes Dashboard Tab — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a "Pattern Notes" third tab to the Streamlit dashboard that renders `notes/Patterns/*.md` files with Obsidian callouts styled as colored HTML boxes.

**Architecture:** A new pure module `dsa_coach/web/notes.py` handles all filesystem + transformation logic (no Streamlit dependency in its pure functions). `dashboard.py` imports from it and adds the third tab. Tests cover the two pure functions via TDD.

**Tech Stack:** Python 3.11+, Streamlit, `re` (stdlib), `pathlib` (stdlib), pytest

---

## File Map

| Action | Path | Responsibility |
|---|---|---|
| Create | `dsa_coach/web/notes.py` | Index loading, callout transformation, note rendering |
| Modify | `dsa_coach/web/dashboard.py` | Add `"Pattern Notes"` tab + `render_notes_tab()` |
| Create | `tests/web/test_notes.py` | Unit tests for `load_notes_index` and `transform_obsidian_markdown` |

---

## Task 1: Test and implement `load_notes_index`

**Files:**
- Create: `dsa_coach/web/notes.py`
- Create: `tests/web/test_notes.py`

- [ ] **Step 1.1: Write the failing tests**

Create `tests/web/test_notes.py`:

```python
from __future__ import annotations

from pathlib import Path

import pytest

from dsa_coach.web.notes import load_notes_index


def _write_note(directory: Path, stem: str, *, title: str, date: str = "2026-06-12", sessions: int = 5) -> Path:
    path = directory / f"{stem}.md"
    path.write_text(
        f"---\ntitle: {title}\ndate: {date}\nsource_sessions: {sessions}\n---\n\n# {title}\n",
        encoding="utf-8",
    )
    return path


def test_load_notes_index_empty_dir(tmp_path: Path) -> None:
    result = load_notes_index(tmp_path)
    assert result == []


def test_load_notes_index_missing_dir(tmp_path: Path) -> None:
    result = load_notes_index(tmp_path / "nonexistent")
    assert result == []


def test_load_notes_index_parses_frontmatter(tmp_path: Path) -> None:
    _write_note(tmp_path, "Graphs", title="Graphs", date="2026-06-12", sessions=15)
    result = load_notes_index(tmp_path)
    assert len(result) == 1
    assert result[0]["display_name"] == "Graphs"
    assert result[0]["date"] == "2026-06-12"
    assert result[0]["source_sessions"] == 15
    assert result[0]["path"] == tmp_path / "Graphs.md"


def test_load_notes_index_missing_frontmatter(tmp_path: Path) -> None:
    (tmp_path / "Arrays.md").write_text("# Arrays\n\nSome content.\n", encoding="utf-8")
    result = load_notes_index(tmp_path)
    assert len(result) == 1
    assert result[0]["display_name"] == "Arrays"
    assert result[0]["date"] == "—"
    assert result[0]["source_sessions"] == 0


def test_load_notes_index_sorted_alphabetically(tmp_path: Path) -> None:
    for name in ["Trees", "Graphs", "Arrays"]:
        _write_note(tmp_path, name, title=name)
    result = load_notes_index(tmp_path)
    assert [e["display_name"] for e in result] == ["Arrays", "Graphs", "Trees"]
```

- [ ] **Step 1.2: Run tests to verify they fail**

```bash
pytest tests/web/test_notes.py -v
```

Expected: `ModuleNotFoundError: No module named 'dsa_coach.web.notes'`

- [ ] **Step 1.3: Create `dsa_coach/web/notes.py` with `load_notes_index`**

```python
"""Pattern notes rendering for the Streamlit dashboard."""
from __future__ import annotations

import re
from pathlib import Path

import streamlit as st

# ── callout style map ─────────────────────────────────────────────────────────
_CALLOUT_STYLES: dict[str, tuple[str, str, str]] = {
    "warning": ("⚠️", "#f59e0b", "#fffbeb"),
    "success": ("✅", "#10b981", "#f0fdf4"),
    "note":    ("ℹ️", "#3b82f6", "#eff6ff"),
    "info":    ("ℹ️", "#3b82f6", "#eff6ff"),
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
        entries.append({
            "display_name": str(meta.get("title", path.stem)),
            "path": path,
            "date": str(meta.get("date", "—")),
            "source_sessions": int(meta.get("source_sessions", 0)),
        })
    return sorted(entries, key=lambda e: e["display_name"])
```

- [ ] **Step 1.4: Run tests to verify they pass**

```bash
pytest tests/web/test_notes.py -v
```

Expected: 5 tests PASSED

- [ ] **Step 1.5: Commit**

```bash
git add dsa_coach/web/notes.py tests/web/test_notes.py
git commit -m "feat: add notes index loader with tests"
```

---

## Task 2: Test and implement `transform_obsidian_markdown`

**Files:**
- Modify: `dsa_coach/web/notes.py` (add the function)
- Modify: `tests/web/test_notes.py` (add the tests)

- [ ] **Step 2.1: Add failing tests to `tests/web/test_notes.py`**

Append to the existing file:

```python
from dsa_coach.web.notes import transform_obsidian_markdown


def test_strips_yaml_frontmatter() -> None:
    content = "---\ntitle: Graphs\ndate: 2026-06-12\n---\n\n# Graphs\n\nBody text.\n"
    result = transform_obsidian_markdown(content)
    assert "title: Graphs" not in result
    assert "# Graphs" in result
    assert "Body text." in result


def test_warning_callout_becomes_orange_div() -> None:
    content = "> [!warning] Watch out\n> This is a warning body.\n"
    result = transform_obsidian_markdown(content)
    assert "<div" in result
    assert "#f59e0b" in result
    assert "Watch out" in result
    assert "This is a warning body." in result


def test_success_callout_becomes_green_div() -> None:
    content = "> [!success] Great job\n> You nailed it.\n"
    result = transform_obsidian_markdown(content)
    assert "#10b981" in result
    assert "Great job" in result


def test_note_callout_becomes_blue_div() -> None:
    content = "> [!note] Just a note\n> Some info here.\n"
    result = transform_obsidian_markdown(content)
    assert "#3b82f6" in result


def test_info_callout_becomes_blue_div() -> None:
    content = "> [!info] FYI\n> Info body.\n"
    result = transform_obsidian_markdown(content)
    assert "#3b82f6" in result


def test_foldable_callout_dash_stripped() -> None:
    """[!warning]- foldable variant: dash is not treated as part of the title."""
    content = "> [!warning]- Foldable warning\n> Body here.\n"
    result = transform_obsidian_markdown(content)
    assert "#f59e0b" in result
    assert "Foldable warning" in result
    assert "-" not in result.split("Foldable")[0].split("<strong>")[-1]


def test_unknown_callout_type_uses_default_style() -> None:
    content = "> [!custom] Custom type\n> Body.\n"
    result = transform_obsidian_markdown(content)
    assert "<div" in result
    assert "#6b7280" in result


def test_multiline_callout_body_joined() -> None:
    content = "> [!note] Title\n> Line 1\n> Line 2\n> Line 3\n"
    result = transform_obsidian_markdown(content)
    assert "Line 1" in result
    assert "Line 2" in result
    assert "Line 3" in result


def test_non_callout_markdown_passes_through_unchanged() -> None:
    content = "# Header\n\nSome **bold** text.\n\n| A | B |\n|---|---|\n| 1 | 2 |\n"
    result = transform_obsidian_markdown(content)
    assert "# Header" in result
    assert "Some **bold** text." in result
    assert "| A | B |" in result


def test_code_block_passes_through_unchanged() -> None:
    content = "```python\ndef foo():\n    return 1\n```\n"
    result = transform_obsidian_markdown(content)
    assert "def foo():" in result
```

- [ ] **Step 2.2: Run tests to verify they fail**

```bash
pytest tests/web/test_notes.py -v -k "transform"
```

Expected: `ImportError` — `transform_obsidian_markdown` not yet defined

- [ ] **Step 2.3: Add `_callout_html` helper and `transform_obsidian_markdown` to `dsa_coach/web/notes.py`**

Add after the `load_notes_index` function:

```python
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
```

- [ ] **Step 2.4: Run tests to verify they pass**

```bash
pytest tests/web/test_notes.py -v
```

Expected: all tests PASSED

- [ ] **Step 2.5: Commit**

```bash
git add dsa_coach/web/notes.py tests/web/test_notes.py
git commit -m "feat: add callout transformer with tests"
```

---

## Task 3: Add `render_pattern_note` and integrate the tab into the dashboard

**Files:**
- Modify: `dsa_coach/web/notes.py` (add `render_pattern_note`)
- Modify: `dsa_coach/web/dashboard.py` (add tab + `render_notes_tab`)

- [ ] **Step 3.1: Add `render_pattern_note` to `dsa_coach/web/notes.py`**

Append at the end of the file:

```python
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
```

- [ ] **Step 3.2: Add `render_notes_tab` and update `main()` in `dsa_coach/web/dashboard.py`**

At the top of `dashboard.py`, after the existing imports, add:

```python
from pathlib import Path

from dsa_coach.web.notes import load_notes_index, render_pattern_note

_NOTES_DIR = Path(__file__).resolve().parents[2] / "notes" / "Patterns"
```

Add the new function (place it before `main()`):

```python
def render_notes_tab() -> None:
    """Third dashboard tab: browse and render generated pattern notes."""
    entries = load_notes_index(_NOTES_DIR)
    if not entries:
        st.info(
            "No notes yet — run: python scripts/generate_pattern_notes.py --apply"
        )
        return

    names = [e["display_name"] for e in entries]
    selected = st.selectbox("Pattern", names, label_visibility="collapsed")
    entry = next(e for e in entries if e["display_name"] == selected)
    render_pattern_note(entry["path"])
```

Replace the existing `st.tabs` call in `main()`:

```python
# Before:
tab_cmd, tab_matrix = st.tabs(["Command Center", "Practice Matrix"])
with tab_cmd:
    render_command_center(data)
with tab_matrix:
    render_matrix_tab(data)

# After:
tab_cmd, tab_matrix, tab_notes = st.tabs(
    ["Command Center", "Practice Matrix", "Pattern Notes"]
)
with tab_cmd:
    render_command_center(data)
with tab_matrix:
    render_matrix_tab(data)
with tab_notes:
    render_notes_tab()
```

- [ ] **Step 3.3: Run the full test suite**

```bash
pytest -v
```

Expected: all existing tests still pass, no new failures

- [ ] **Step 3.4: Commit**

```bash
git add dsa_coach/web/notes.py dsa_coach/web/dashboard.py
git commit -m "feat: add Pattern Notes tab to dashboard"
```

---

## Task 4: Manual verification

- [ ] **Step 4.1: Start the dashboard**

```bash
python coach.py dashboard
```

Expected: Streamlit opens in browser, three tabs visible: "Command Center", "Practice Matrix", "Pattern Notes"

- [ ] **Step 4.2: Verify the Pattern Notes tab**

Navigate to "Pattern Notes" tab. Check:
- Selectbox shows "Graphs" (the only existing note)
- Metadata line shows correct date and session count
- `> [!warning]` callouts render as orange left-border boxes
- `> [!success]` callouts render as green left-border boxes
- `> [!note]` callouts render as blue left-border boxes
- Code blocks render with syntax highlighting
- Tables render as formatted tables
- No raw `---` frontmatter visible in the rendered output

- [ ] **Step 4.3: Stop the dashboard**

```bash
python coach.py dashboard --stop
```
