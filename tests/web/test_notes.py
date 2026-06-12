from __future__ import annotations

from pathlib import Path

from dsa_coach.web.notes import load_notes_index, transform_obsidian_markdown


def _write_note(
    directory: Path,
    stem: str,
    *,
    title: str,
    date: str = "2026-06-12",
    sessions: int = 5,
) -> Path:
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
