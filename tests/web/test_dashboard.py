"""Tests for Streamlit dashboard rendering logic."""

from __future__ import annotations

from dataclasses import dataclass

from dsa_coach.web import dashboard


@dataclass
class DummyContext:
    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False


class FakeStreamlit:
    def __init__(self, select_values: list[str] | None = None):
        self.select_values = list(select_values or [])
        self.dataframes: list[list[dict]] = []
        self.info_messages: list[str] = []
        self.success_messages: list[str] = []
        self.caption_messages: list[str] = []
        self.metric_calls: list[tuple[str, object, object]] = []
        self.title_calls: list[str] = []
        self.markdown_calls: list[str] = []
        self.progress_calls: list[tuple[float, str]] = []
        self.plotly_calls: list[object] = []
        self.tab_labels: list[str] = []
        self.date_value = None
        self.warning_messages: list[str] = []
        self.container_heights: list[object] = []

    def columns(self, spec):
        count = spec if isinstance(spec, int) else len(spec)
        return [DummyContext() for _ in range(count)]

    def tabs(self, labels):
        self.tab_labels = list(labels)
        return [DummyContext() for _ in labels]

    def container(self, *_args, **kwargs):
        self.container_heights.append(kwargs.get("height"))
        return DummyContext()

    def date_input(self, *_args, **_kwargs):
        return self.date_value

    def warning(self, message: str):
        self.warning_messages.append(message)

    def selectbox(self, *_args, **_kwargs):
        return self.select_values.pop(0)

    def dataframe(self, data, **_kwargs):
        self.dataframes.append(data)

    def info(self, message: str):
        self.info_messages.append(message)

    def success(self, message: str):
        self.success_messages.append(message)

    def metric(self, label, value, delta=None):
        self.metric_calls.append((label, value, delta))

    def title(self, message: str):
        self.title_calls.append(message)

    def markdown(self, message: str, **_kwargs):
        self.markdown_calls.append(message)

    def caption(self, message: str, **_kwargs):
        self.caption_messages.append(message)

    def progress(self, value: float, text: str):
        self.progress_calls.append((value, text))

    def plotly_chart(self, fig, **_kwargs):
        self.plotly_calls.append(fig)

    def expander(self, *_args, **_kwargs):
        return DummyContext()


def _sample_dashboard_data() -> dict:
    return {
        "foundation": {"completed": 8},
        "total_slice_problems": 10,
        "total_slice_completed": 6,
        "slices": [
            {
                "slice": 1,
                "name": "Core",
                "completed": 3,
                "total": 3,
                "readiness_pct": 100,
            },
            {
                "slice": 2,
                "name": "Advanced",
                "completed": 2,
                "total": 2,
                "readiness_pct": 100,
            },
            {
                "slice": 3,
                "name": "Stretch",
                "completed": 1,
                "total": 5,
                "readiness_pct": 20,
            },
        ],
        "velocity": {
            "avg_per_week": 4,
            "power_day": "Tuesday",
            "calendar_data": [],
        },
        "due_reviews": [],
        "streak": 7,
        "countdown": {"interview_date": "2026-06-14", "days_left": 15},
        "review_queue": {
            "overdue": [
                {
                    "quest_id": "trapping_rain_water",
                    "pattern_id": "two_pointers",
                    "due_date": "2026-05-27",
                    "days_overdue": 3,
                    "review_count": 1,
                }
            ],
            "due_today": [],
            "upcoming": [],
        },
        "readiness_estimate": 72,
        "weak_patterns": [],
        "matrix": {
            "days": ["2026-05-29", "2026-05-30"],
            "patterns": [
                {
                    "pattern": "two_pointers",
                    "pattern_name": "Two Pointers",
                    "problems": [
                        {
                            "name": "Two Sum II",
                            "status": "ok",
                            "first_solved": "2026-05-29",
                            "cells": {"2026-05-29": "first"},
                        }
                    ],
                }
            ],
        },
        "patterns": [
            {
                "pattern_id": "sliding_window",
                "pattern_name": "Sliding Window",
                "progress": 60,
                "completed": 3,
                "total": 5,
                "status": "In Progress",
                "is_critical_gap": False,
            }
        ],
        "problems": [
            {
                "problem_name": "Two Sum",
                "pattern_id": "hash_map",
                "pattern_name": "Hash Map",
                "slice": 1,
                "difficulty": "easy",
                "status": "Done",
            },
            {
                "problem_name": "Three Sum",
                "pattern_id": "two_pointers",
                "pattern_name": "Two Pointers",
                "slice": 2,
                "difficulty": "medium",
                "status": "Todo",
            },
        ],
    }


def test_render_problem_table_applies_filters(monkeypatch):
    fake_st = FakeStreamlit(select_values=["S1", "All", "Done"])
    monkeypatch.setattr(dashboard, "st", fake_st)

    dashboard.render_problem_table(_sample_dashboard_data())

    assert len(fake_st.dataframes) == 1
    rows = fake_st.dataframes[0]
    assert len(rows) == 1
    assert rows[0]["Problem"] == "Two Sum"


def test_render_problem_table_shows_info_when_no_matches(monkeypatch):
    fake_st = FakeStreamlit(select_values=["S3", "All", "All"])
    monkeypatch.setattr(dashboard, "st", fake_st)

    dashboard.render_problem_table(_sample_dashboard_data())

    assert fake_st.dataframes == []
    assert fake_st.info_messages == ["No problems match filters"]


def test_render_due_reviews_compact_shows_success_when_empty(monkeypatch):
    fake_st = FakeStreamlit()
    monkeypatch.setattr(dashboard, "st", fake_st)

    dashboard.render_due_reviews_compact({"due_reviews": []})

    assert fake_st.success_messages == ["None due!"]


def test_render_activity_compact_shows_info_when_no_calendar_data(monkeypatch):
    fake_st = FakeStreamlit()
    monkeypatch.setattr(dashboard, "st", fake_st)

    dashboard.render_activity_compact({"velocity": {"calendar_data": []}})

    assert fake_st.info_messages == ["No data yet"]


def test_render_activity_compact_all_zero_flags_no_recent_activity(monkeypatch):
    fake_st = FakeStreamlit()
    monkeypatch.setattr(dashboard, "st", fake_st)

    data = {
        "velocity": {
            "calendar_data": [
                {"date": "2026-05-29", "count": 0, "weekday": "Fri", "iso_week": 22},
                {"date": "2026-05-30", "count": 0, "weekday": "Sat", "iso_week": 22},
            ],
            "avg_per_week": 0,
            "power_day": None,
        },
        "total_slice_problems": 10,
        "total_slice_completed": 0,
    }

    dashboard.render_activity_compact(data)

    # A heatmap is still drawn, but it's clearly labelled as empty (not "all green").
    assert fake_st.plotly_calls
    assert "No problems solved in the last 6 weeks." in fake_st.caption_messages


def test_render_compact_stats_sets_readiness_metric(monkeypatch):
    fake_st = FakeStreamlit()
    monkeypatch.setattr(dashboard, "st", fake_st)

    dashboard.render_compact_stats(_sample_dashboard_data())

    readiness_metrics = [m for m in fake_st.metric_calls if m[0] == "Readiness"]
    assert readiness_metrics
    assert readiness_metrics[0][1] == "85%"


def test_render_command_center_shows_readiness_and_overdue(monkeypatch):
    fake_st = FakeStreamlit()
    monkeypatch.setattr(dashboard, "st", fake_st)

    dashboard.render_command_center(_sample_dashboard_data())

    readiness = [m for m in fake_st.metric_calls if m[0] == "Readiness (est.)"]
    assert readiness and readiness[0][1] == "72%"
    blob = " ".join(fake_st.caption_messages + fake_st.markdown_calls)
    assert "trapping_rain_water" in blob or "Trapping Rain Water" in blob
    # Single-view: the long review list lives in a fixed-height (scrollable) card.
    assert any(isinstance(h, int) for h in fake_st.container_heights)


def test_render_practice_matrix_emits_markdown(monkeypatch):
    fake_st = FakeStreamlit()
    monkeypatch.setattr(dashboard, "st", fake_st)

    dashboard.render_practice_matrix(_sample_dashboard_data())

    blob = " ".join(fake_st.markdown_calls)
    assert "Two Pointers" in blob
    assert "Two Sum II" in blob
    # Solved column with the first-solve date shows past work even when day-cells are empty.
    assert "Solved" in blob
    assert "May 29" in blob


def test_dashboard_main_renders_three_tabs(monkeypatch):
    fake_st = FakeStreamlit()
    data = _sample_dashboard_data()
    calls: dict[str, int] = {}

    monkeypatch.setattr(dashboard, "st", fake_st)
    monkeypatch.setattr(dashboard, "get_dashboard_data", lambda: data)
    monkeypatch.setattr(
        dashboard, "render_command_center", lambda _d: calls.__setitem__("cmd", 1)
    )
    monkeypatch.setattr(
        dashboard, "render_matrix_tab", lambda _d: calls.__setitem__("matrix_tab", 1)
    )
    monkeypatch.setattr(
        dashboard, "render_notes_tab", lambda: calls.__setitem__("notes_tab", 1)
    )

    dashboard.main()

    assert fake_st.tab_labels == ["Command Center", "Practice Matrix", "Pattern Notes"]
    assert calls.get("cmd") == 1
    assert calls.get("matrix_tab") == 1
    assert calls.get("notes_tab") == 1
