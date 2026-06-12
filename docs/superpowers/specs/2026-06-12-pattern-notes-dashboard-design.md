# Pattern Notes Tab — Dashboard Design

**Date:** 2026-06-12  
**Status:** Approved

## Problem

Pattern notes are generated via `python scripts/generate_pattern_notes.py --apply` and written to `notes/Patterns/*.md` as Obsidian Flavored Markdown (OFM). They contain rich structured content (revision summaries, mistake logs, implementation templates) but are currently only viewable in Obsidian or a text editor. The dashboard has no way to surface them.

## Goal

Add a "Pattern Notes" tab to the Streamlit dashboard that renders existing pattern notes with nice formatting, using OFM-to-HTML transformation for Obsidian-specific callouts.

## Scope

- Read-only: display existing notes from `notes/Patterns/`
- No generation, editing, or syncing from the dashboard
- No changes to storage layer, agent tools, or `data.py`

---

## Architecture

### New file: `dsa_coach/web/notes.py`

Three functions:

**`load_notes_index(notes_dir: Path) -> list[dict]`**  
Scans `notes/Patterns/*.md`, parses YAML frontmatter from each, returns a list of dicts sorted by pattern name:
```python
{"display_name": "Graphs", "path": Path("notes/Patterns/Graphs.md"), "date": "2026-06-12", "source_sessions": 15}
```
Returns `[]` if the directory doesn't exist or contains no `.md` files.

**`transform_obsidian_markdown(content: str) -> str`**  
Two-step transformation applied before passing content to `st.markdown()`:
1. Strip YAML frontmatter (the `---…---` block at the top of the file)
2. Convert Obsidian callouts to styled HTML `<div>` boxes. Mapping:
   - `[!warning]` → orange left-border (`#f59e0b` border, `#fffbeb` background)
   - `[!success]` → green left-border (`#10b981` border, `#f0fdf4` background)
   - `[!note]` / `[!info]` → blue left-border (`#3b82f6` border, `#eff6ff` background)
   
   A callout block is all consecutive `>` lines starting from the `> [!type]` line. Continuation lines (`> text`) are appended to the same box. The regex must handle Obsidian's foldable variant (`> [!type]-`) by treating the optional trailing `-` as part of the type token, not the title.

**`render_pattern_note(path: Path) -> None`**  
Reads the file, calls `transform_obsidian_markdown`, shows a compact metadata line (`Generated: {date} · Source sessions: {n}`), then renders the body with `st.markdown(body, unsafe_allow_html=True)`.

### Changes to `dsa_coach/web/dashboard.py`

- Add `"Pattern Notes"` to the `st.tabs(...)` call in `main()`
- Add `render_notes_tab()` function:
  - `NOTES_DIR` is resolved at module level: `Path(__file__).resolve().parents[2] / "notes" / "Patterns"` (parents[2] = project root, since dashboard.py lives at `dsa_coach/web/dashboard.py`)
  - Calls `load_notes_index(NOTES_DIR)`
  - If empty: shows `st.info("No notes yet — run python scripts/generate_pattern_notes.py --apply")`
  - Otherwise: `st.selectbox` with pattern names → calls `render_pattern_note(selected_path)`

---

## Data Flow

```
notes/Patterns/*.md
  → load_notes_index()       [parse frontmatter, build index]
  → selectbox (user picks)
  → render_pattern_note()
      → transform_obsidian_markdown()   [strip frontmatter, convert callouts]
      → st.markdown(unsafe_allow_html=True)
```

---

## Callout Transformation Detail

Obsidian callout syntax:
```
> [!warning] Optional title
> Body line 1
> Body line 2
```

Transformed to:
```html
<div style="border-left:4px solid #f59e0b;background:#fffbeb;padding:0.5rem 0.75rem;margin:0.5rem 0;border-radius:0 4px 4px 0">
  <strong>⚠️ Optional title</strong><br>Body line 1<br>Body line 2
</div>
```

Callout type → icon + color mapping:
| Type | Icon | Border | Background |
|---|---|---|---|
| warning | ⚠️ | `#f59e0b` | `#fffbeb` |
| success | ✅ | `#10b981` | `#f0fdf4` |
| note / info | ℹ️ | `#3b82f6` | `#eff6ff` |
| (default) | 📌 | `#6b7280` | `#f9fafb` |

---

## Error Handling

- If a note file can't be read (permissions, encoding): show `st.error("Could not read note: {filename}")`
- Malformed or missing frontmatter: metadata line shows `—` for unknown fields; rendering continues
- `notes/Patterns/` directory missing: `load_notes_index` returns `[]`; tab shows the info message

---

## Testing

- Unit tests in `tests/web/test_notes.py`
- Test `load_notes_index` with a tmp directory: empty dir, one valid note, note with missing frontmatter
- Test `transform_obsidian_markdown`: frontmatter stripped, each callout type converted, non-callout content unchanged
- No Streamlit render tests (UI only verified manually)

---

## Out of Scope

- Triggering note generation from the dashboard
- Editing notes in the dashboard
- Showing notes for patterns that don't have a file yet
- Full Obsidian embed/wikilink resolution
