from __future__ import annotations

from pathlib import Path

from dsa_coach.web.notes import load_notes_index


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
