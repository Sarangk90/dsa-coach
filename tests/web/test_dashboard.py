"""Tests for Streamlit dashboard rendering logic."""

from __future__ import annotations

from dataclasses import dataclass
from types import SimpleNamespace
from typing import Any

from dsa_coach.web import dashboard


@dataclass
class DummyContext:
    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False


class FakeSessionState(dict):
    """Minimal stand-in for ``st.session_state`` (attribute + dict access)."""

    def __getattr__(self, name):
        try:
            return self[name]
        except KeyError as exc:
            raise AttributeError(name) from exc

    def __setattr__(self, name, value):
        self[name] = value


class _FakeColumnConfig:
    """Stand-in for `st.column_config` - the dashboard only needs the
    constructor calls to not blow up; the returned value is never inspected."""

    @staticmethod
    def TextColumn(*_args, **_kwargs):
        return None


class FakeStreamlit:
    column_config = _FakeColumnConfig()

    def __init__(
        self,
        select_values: list[str] | None = None,
        query_params: dict[str, str] | None = None,
        button_returns: dict[str, bool] | None = None,
        checkbox_returns: dict[str, bool] | None = None,
        text_input_returns: dict[str, str] | None = None,
        dataframe_selection_returns: dict[str, list[int]] | None = None,
    ):
        self.select_values = list(select_values or [])
        self.dataframes: list[list[dict]] = []
        self.dataframe_keys: list[object] = []
        # Row-selection support: a click is simulated by pre-loading the
        # table's `key` with the selected row indices (default: none selected).
        # Mirrors real `st.dataframe`'s return shape exactly:
        # `{"selection": {"rows": [...], ...}}` (a plain dict, not an
        # attribute-accessible object - confirmed against the real widget).
        self.dataframe_selection_returns: dict[str, list[int]] = dict(
            dataframe_selection_returns or {}
        )
        self.info_messages: list[str] = []
        self.success_messages: list[str] = []
        self.error_messages: list[str] = []
        self.caption_messages: list[str] = []
        self.metric_calls: list[tuple[str, object, object]] = []
        self.title_calls: list[str] = []
        self.markdown_calls: list[str] = []
        self.html_calls: list[str] = []
        self.progress_calls: list[tuple[float, str]] = []
        self.plotly_calls: list[object] = []
        self.tab_labels: list[str] = []
        self.segmented_options: list[str] = []
        self.segmented_calls: list[tuple[str, list[str]]] = []
        self.gdd_source: object = "__unset__"
        self.session_state = FakeSessionState()
        self.query_params: dict[str, str] = dict(query_params or {})
        self.date_value = None
        self.warning_messages: list[str] = []
        self.container_heights: list[object] = []
        self.button_calls: list[str] = []
        self.button_keys: list[object] = []
        self.expander_labels: list[str] = []
        # Named-button/checkbox support: a click is simulated by pre-loading
        # this widget's `key` into the returns map (default: not clicked).
        self.button_returns: dict[str, bool] = dict(button_returns or {})
        self.checkbox_returns: dict[str, bool] = dict(checkbox_returns or {})
        self.text_input_returns: dict[str, str] = dict(text_input_returns or {})
        self.toast_messages: list[str] = []
        self.rerun_calls: int = 0

    def set_page_config(self, **_kwargs):
        pass

    def columns(self, spec):
        count = spec if isinstance(spec, int) else len(spec)
        return [DummyContext() for _ in range(count)]

    def tabs(self, labels):
        self.tab_labels = list(labels)
        return [DummyContext() for _ in labels]

    def segmented_control(self, _label, options, key=None, **_kwargs):
        self.segmented_options = list(options)
        self.segmented_calls.append((_label, list(options)))
        if key is not None:
            return self.session_state.get(key)
        return None

    def container(self, *_args, **kwargs):
        self.container_heights.append(kwargs.get("height"))
        return DummyContext()

    def date_input(self, *_args, **_kwargs):
        return self.date_value

    def warning(self, message: str):
        self.warning_messages.append(message)

    def selectbox(self, *_args, **_kwargs):
        return self.select_values.pop(0)

    def dataframe(self, data, key=None, **_kwargs):
        self.dataframes.append(data)
        self.dataframe_keys.append(key)
        rows = self.dataframe_selection_returns.get(key, [])
        return {"selection": {"rows": rows, "columns": [], "cells": []}}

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

    def html(self, message: str, **_kwargs):
        self.html_calls.append(message)

    def caption(self, message: str, **_kwargs):
        self.caption_messages.append(message)

    def progress(self, value: float, text: str):
        self.progress_calls.append((value, text))

    def plotly_chart(self, fig, **_kwargs):
        self.plotly_calls.append(fig)

    def expander(self, *args, **_kwargs):
        if args:
            self.expander_labels.append(args[0])
        return DummyContext()

    def button(self, label, key=None, **_kwargs):
        self.button_calls.append(label)
        self.button_keys.append(key)
        return self.button_returns.get(key, False)

    def checkbox(self, _label, key=None, **_kwargs):
        return self.checkbox_returns.get(key, False)

    def number_input(self, _label, value=0, **_kwargs):
        return value

    def text_input(self, _label, key=None, **_kwargs):
        return self.text_input_returns.get(key, "")

    def toast(self, message, **_kwargs):
        self.toast_messages.append(message)

    def rerun(self):
        self.rerun_calls += 1

    def error(self, message: str):
        self.error_messages.append(message)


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
                    "done": 1,
                    "total": 3,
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


def test_command_center_hides_slice_card_under_neetcode(monkeypatch):
    fake_st = FakeStreamlit()
    monkeypatch.setattr(dashboard, "st", fake_st)

    data = _sample_dashboard_data()
    data["source"] = "neetcode_150"
    dashboard.render_command_center(data)

    assert "**Slice coverage**" not in fake_st.markdown_calls
    # Focus-next still renders so the card isn't empty.
    assert "**Focus next**" in fake_st.markdown_calls


def test_command_center_shows_slice_card_for_fast_track(monkeypatch):
    fake_st = FakeStreamlit()
    monkeypatch.setattr(dashboard, "st", fake_st)

    data = _sample_dashboard_data()
    data["source"] = "fast_track"
    dashboard.render_command_center(data)

    assert "**Slice coverage**" in fake_st.markdown_calls


def test_render_practice_matrix_emits_markdown(monkeypatch):
    fake_st = FakeStreamlit()
    monkeypatch.setattr(dashboard, "st", fake_st)

    dashboard.render_practice_matrix(_sample_dashboard_data())

    blob = " ".join(fake_st.markdown_calls)
    assert "Two Pointers" in blob
    assert "Two Sum II" in blob
    # Per-pattern done/total count badge is rendered in the section header.
    assert "1/3" in blob
    # Solved column with the first-solve date shows past work even when day-cells are empty.
    assert "Solved" in blob
    assert "May 29" in blob


def test_matrix_colgroup_has_no_flex_column():
    """Every matrix column is fixed-width so the Problem column can't absorb all
    the slack and crush the day grid (regression from the collapsible rewrite)."""
    cg = dashboard._matrix_colgroup(["2026-05-29", "2026-05-30"])
    assert "<col>" not in cg  # no width-less (flexing) column
    assert cg.count("<col ") == 6  # status, problem, solved, due + 2 day cols


def test_render_practice_matrix_shows_event_cell_tooltip_on_hover(monkeypatch):
    """A day-cell with event data wraps its glyph in a hover trigger carrying that
    day's facts and the problem's mistakes."""
    fake_st = FakeStreamlit()
    monkeypatch.setattr(dashboard, "st", fake_st)

    data = _sample_dashboard_data()
    data["matrix"] = {
        "days": ["2026-05-29"],
        "patterns": [
            {
                "pattern": "two_pointers",
                "pattern_name": "Two Pointers",
                "done": 1,
                "total": 1,
                "mistakes": [],
                "concept_notes": [],
                "concept_notes_total": 0,
                "struggling_concepts": [],
                "problems": [
                    {
                        "name": "Two Sum II",
                        "status": "ok",
                        "first_solved": "2026-05-29",
                        "cells": {"2026-05-29": "first"},
                        "cell_events": {
                            "2026-05-29": {
                                "event_type": "solve",
                                "success": True,
                                "time_minutes": 15,
                                "hints_used": 0,
                            }
                        },
                        "mistakes": [
                            {
                                "mistake_type": "logic",
                                "description": "picked wrong pointer",
                                "lesson_learned": None,
                                "recurrence_count": 1,
                            }
                        ],
                    }
                ],
            }
        ],
    }

    dashboard.render_practice_matrix(data)

    blob = " ".join(fake_st.markdown_calls)
    assert 'class="dsa-tt"' in blob
    assert "Hints used: 0" in blob
    assert "Time: 15m" in blob
    assert "picked wrong pointer" in blob


def test_render_practice_matrix_pattern_header_hover_shows_mistakes_and_notes(
    monkeypatch,
):
    fake_st = FakeStreamlit()
    monkeypatch.setattr(dashboard, "st", fake_st)

    data = _sample_dashboard_data()
    data["matrix"] = {
        "days": ["2026-05-29"],
        "patterns": [
            {
                "pattern": "two_pointers",
                "pattern_name": "Two Pointers",
                "done": 1,
                "total": 1,
                "mistakes": [
                    {
                        "mistake_type": "logic",
                        "description": "pattern-wide issue",
                        "lesson_learned": None,
                        "recurrence_count": 2,
                    }
                ],
                "concept_notes": [
                    {
                        "concept": "two pointer setup",
                        "notes": "good grasp",
                        "understood": True,
                    }
                ],
                "concept_notes_total": 1,
                "struggling_concepts": [],
                "problems": [
                    {
                        "name": "Two Sum II",
                        "status": "ok",
                        "first_solved": "2026-05-29",
                        "cells": {},
                        "cell_events": {},
                        "mistakes": [],
                    }
                ],
            }
        ],
    }

    dashboard.render_practice_matrix(data)

    blob = " ".join(fake_st.markdown_calls)
    assert "pattern-wide issue" in blob
    assert "flagged 2x in this pattern" in blob
    assert "two pointer setup" in blob


def test_render_practice_matrix_no_new_data_has_no_tooltip_markup(monkeypatch):
    """Backward compatibility: fixtures without the new fields (cell_events,
    mistakes, concept_notes, struggling_concepts — as in _sample_dashboard_data())
    render exactly as before, with no tooltip wrapper anywhere."""
    fake_st = FakeStreamlit()
    monkeypatch.setattr(dashboard, "st", fake_st)

    dashboard.render_practice_matrix(_sample_dashboard_data())

    blob = " ".join(fake_st.markdown_calls)
    assert 'class="dsa-tt"' not in blob


def test_render_key_metrics_emits_status_strip(monkeypatch):
    """The shared key-metrics strip shows the five Command Center headline stats."""
    fake_st = FakeStreamlit()
    monkeypatch.setattr(dashboard, "st", fake_st)

    dashboard.render_key_metrics(_sample_dashboard_data())

    labels = [m[0] for m in fake_st.metric_calls]
    assert labels == [
        "Interview in",
        "Readiness (est.)",
        "Solved",
        "Reviews due",
        "Streak",
    ]


def test_render_matrix_tab_includes_key_metrics(monkeypatch):
    """The Practice Matrix tab surfaces headline metrics and controls in one row."""
    fake_st = FakeStreamlit()
    monkeypatch.setattr(dashboard, "st", fake_st)
    monkeypatch.setattr(dashboard, "render_practice_matrix", lambda _d: None)

    class FakeDB:
        def get_interview_date(self):
            return None

        def set_interview_date(self, *_args):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            pass

    from dsa_coach.storage import sync as sync_mod

    monkeypatch.setattr(sync_mod, "SyncDatabase", FakeDB)

    dashboard.render_matrix_tab(_sample_dashboard_data())

    labels = [m[0] for m in fake_st.metric_calls]
    assert "Readiness (est.)" in labels
    assert "Streak" in labels


def test_render_matrix_header_renders_button_and_timestamp(monkeypatch):
    """The matrix header row includes a refresh button and a last-loaded time."""
    fake_st = FakeStreamlit()
    monkeypatch.setattr(dashboard, "st", fake_st)

    class FakeDB:
        def get_interview_date(self):
            return None

        def set_interview_date(self, *_args):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            pass

    from dsa_coach.storage import sync as sync_mod

    monkeypatch.setattr(sync_mod, "SyncDatabase", FakeDB)

    dashboard.render_matrix_header(_sample_dashboard_data())

    assert any("Last loaded" in msg for msg in fake_st.caption_messages)


def test_render_practice_matrix_wraps_each_pattern_in_open_details(monkeypatch):
    """Each pattern becomes a collapsible <details> block, open by default."""
    fake_st = FakeStreamlit()
    monkeypatch.setattr(dashboard, "st", fake_st)

    data = _sample_dashboard_data()
    data["matrix"] = {
        "days": ["2026-05-29"],
        "patterns": [
            {
                "pattern": "two_pointers",
                "pattern_name": "Two Pointers",
                "done": 1,
                "total": 3,
                "problems": [
                    {
                        "name": "Two Sum II",
                        "status": "ok",
                        "first_solved": "2026-05-29",
                        "cells": {"2026-05-29": "first"},
                    }
                ],
            },
            {
                "pattern": "sliding_window",
                "pattern_name": "Sliding Window",
                "done": 0,
                "total": 2,
                "problems": [
                    {
                        "name": "Longest Substring",
                        "status": "not_started",
                        "cells": {},
                    }
                ],
            },
        ],
    }

    dashboard.render_practice_matrix(data)

    blob = " ".join(fake_st.markdown_calls)
    # One collapsible, expanded-by-default block per pattern.
    assert blob.count("<details open") == 2
    # The clickable header (summary) carries the pattern name + done/total badge.
    assert blob.count("<summary") == 2
    assert "Two Pointers" in blob
    assert "Sliding Window" in blob
    assert "1/3" in blob
    assert "0/2" in blob


def test_render_practice_matrix_highlights_today_and_future_columns(monkeypatch):
    """Today/future column tints should run down the whole column, not just the header."""
    from datetime import date, timedelta

    fake_st = FakeStreamlit()
    monkeypatch.setattr(dashboard, "st", fake_st)

    today = date.today().isoformat()
    future = (date.today() + timedelta(days=1)).isoformat()

    data = _sample_dashboard_data()
    data["matrix"] = {
        "days": [today, future],
        "patterns": [
            {
                "pattern": "two_pointers",
                "pattern_name": "Two Pointers",
                "done": 1,
                "total": 2,
                "problems": [
                    {
                        "name": "Two Sum II",
                        "status": "due_today",
                        "first_solved": today,
                        "next_review_date": future,
                        "cells": {today: "first"},
                    }
                ],
            }
        ],
    }

    dashboard.render_practice_matrix(data)

    blob = " ".join(fake_st.markdown_calls)
    today_bg = dashboard._PALETTE_LIGHT["today_bg"]
    future_bg = dashboard._PALETTE_LIGHT["future_bg"]
    # Each column tint must appear on more than just its header cell: header +
    # totals row + at least one problem-row body cell.
    assert blob.count(today_bg) >= 3
    assert blob.count(future_bg) >= 3


def _patch_main(monkeypatch, fake_st, calls: dict[str, int]):
    monkeypatch.setattr(dashboard, "st", fake_st)

    def _fake_gdd(source=None):
        fake_st.gdd_source = source
        return _sample_dashboard_data()

    monkeypatch.setattr(dashboard, "get_dashboard_data", _fake_gdd)
    monkeypatch.setattr(
        dashboard, "render_command_center", lambda _d: calls.__setitem__("cmd", 1)
    )
    monkeypatch.setattr(
        dashboard, "render_matrix_tab", lambda _d: calls.__setitem__("matrix_tab", 1)
    )
    monkeypatch.setattr(
        dashboard, "render_notes_tab", lambda: calls.__setitem__("notes_tab", 1)
    )


def test_dashboard_main_offers_all_tabs_and_defaults_to_command_center(monkeypatch):
    fake_st = FakeStreamlit()
    calls: dict[str, int] = {}
    _patch_main(monkeypatch, fake_st, calls)

    dashboard.main()

    # All three views are selectable...
    assert fake_st.segmented_options == [
        "Command Center",
        "Practice Matrix",
        "Pattern Notes",
    ]
    # ...but with no ?tab in the URL only the default view renders.
    assert calls == {"cmd": 1}


def test_dashboard_main_restores_tab_from_query_param(monkeypatch):
    fake_st = FakeStreamlit(query_params={"tab": "Practice Matrix"})
    calls: dict[str, int] = {}
    _patch_main(monkeypatch, fake_st, calls)

    dashboard.main()

    # The Practice Matrix view is restored (not Command Center) after refresh.
    assert calls == {"matrix_tab": 1}
    assert fake_st.session_state["active_tab"] == "Practice Matrix"


def test_dashboard_main_ignores_unknown_query_param(monkeypatch):
    fake_st = FakeStreamlit(query_params={"tab": "bogus"})
    calls: dict[str, int] = {}
    _patch_main(monkeypatch, fake_st, calls)

    dashboard.main()

    assert calls == {"cmd": 1}
    assert fake_st.session_state["active_tab"] == "Command Center"


def test_dashboard_main_defaults_source_to_fast_track(monkeypatch):
    fake_st = FakeStreamlit()
    calls: dict[str, int] = {}
    _patch_main(monkeypatch, fake_st, calls)

    dashboard.main()

    # The source lens defaults to Fast Track and is passed to the aggregator.
    assert fake_st.gdd_source == "fast_track"
    assert fake_st.session_state["active_source"] == "Fast Track"
    # A source selector offering all three lenses is rendered.
    source_options = [opts for _label, opts in fake_st.segmented_calls]
    assert ["Fast Track", "NeetCode 150", "All"] in source_options


def test_dashboard_main_restores_source_from_query_param(monkeypatch):
    fake_st = FakeStreamlit(query_params={"source": "NeetCode 150"})
    calls: dict[str, int] = {}
    _patch_main(monkeypatch, fake_st, calls)

    dashboard.main()

    assert fake_st.gdd_source == "neetcode_150"
    assert fake_st.session_state["active_source"] == "NeetCode 150"


def test_dashboard_main_all_source_passes_none(monkeypatch):
    fake_st = FakeStreamlit(query_params={"source": "All"})
    calls: dict[str, int] = {}
    _patch_main(monkeypatch, fake_st, calls)

    dashboard.main()

    assert fake_st.gdd_source is None
    assert fake_st.session_state["active_source"] == "All"


def test_dashboard_main_unknown_source_falls_back_to_fast_track(monkeypatch):
    fake_st = FakeStreamlit(query_params={"source": "bogus"})
    calls: dict[str, int] = {}
    _patch_main(monkeypatch, fake_st, calls)

    dashboard.main()

    assert fake_st.gdd_source == "fast_track"
    assert fake_st.session_state["active_source"] == "Fast Track"


# =============================================================================
# Mark progress from the dashboard: review Pass/Fail buttons + solve form.
# See docs/superpowers/specs/2026-08-08-dashboard-progress-marking-design.md.
# =============================================================================


def test_review_row_pass_button_calls_mark_reviewed_and_reruns(monkeypatch):
    fake_st = FakeStreamlit(button_returns={"rev_ok_trapping_rain_water": True})
    monkeypatch.setattr(dashboard, "st", fake_st)

    calls: dict[str, object] = {}

    def fake_mark_reviewed(quest_id, **kwargs):
        calls["quest_id"] = quest_id
        calls["success"] = kwargs.get("success")
        return SimpleNamespace(next_review_in_days=4)

    monkeypatch.setattr(dashboard, "mark_reviewed", fake_mark_reviewed)

    dashboard.render_command_center(_sample_dashboard_data())

    assert calls["quest_id"] == "trapping_rain_water"
    assert calls["success"] is True
    assert fake_st.rerun_calls == 1
    assert any("4" in m for m in fake_st.toast_messages)


def test_review_row_fail_button_calls_mark_reviewed_with_failure(monkeypatch):
    fake_st = FakeStreamlit(button_returns={"rev_no_trapping_rain_water": True})
    monkeypatch.setattr(dashboard, "st", fake_st)

    calls: dict[str, object] = {}

    def fake_mark_reviewed(quest_id, **kwargs):
        calls["success"] = kwargs.get("success")
        return SimpleNamespace(next_review_in_days=1)

    monkeypatch.setattr(dashboard, "mark_reviewed", fake_mark_reviewed)

    dashboard.render_command_center(_sample_dashboard_data())

    assert calls["success"] is False
    assert fake_st.rerun_calls == 1


def test_review_row_buttons_render_but_default_to_unclicked(monkeypatch):
    """Both Pass/Fail glyphs render per queue row; without a simulated click
    neither calls mark_reviewed nor triggers a rerun."""
    fake_st = FakeStreamlit()
    monkeypatch.setattr(dashboard, "st", fake_st)
    called: list[object] = []
    monkeypatch.setattr(dashboard, "mark_reviewed", lambda *a, **k: called.append(1))

    dashboard.render_command_center(_sample_dashboard_data())

    assert called == []
    assert fake_st.rerun_calls == 0
    # _sample_dashboard_data() has exactly one overdue row and none due today.
    assert fake_st.button_calls.count("✅") == 1
    assert fake_st.button_calls.count("❌") == 1


def _solve_form_data() -> dict:
    """Minimal dashboard data with `problem_id`-bearing Todo problems.

    Real dashboard data always carries `problem_id` (see
    `get_all_problems_with_status`); the shared `_sample_dashboard_data()`
    fixture predates that field, so `render_log_solve` treats a missing
    `problem_id` as "nothing loggable" rather than crashing (see the
    backward-compatibility test below).
    """
    return {
        "problems": [
            {
                "problem_id": "two_pointers_three_sum",
                "problem_name": "3Sum",
                "pattern_id": "two_pointers",
                "pattern_name": "Two Pointers",
                "status": "Todo",
            },
            {
                "problem_id": "sliding_window_max_sub",
                "problem_name": "Sliding Window Maximum",
                "pattern_id": "sliding_window",
                "pattern_name": "Sliding Window",
                "status": "Todo",
            },
            {
                "problem_id": "hash_map_two_sum",
                "problem_name": "Two Sum",
                "pattern_id": "hash_map",
                "pattern_name": "Hash Map",
                "status": "Done",
            },
        ],
    }


def test_render_log_solve_backward_compat_with_no_problem_ids(monkeypatch):
    """Fixtures without `problem_id` (e.g. the shared _sample_dashboard_data())
    show the "nothing left" message instead of crashing on a missing key."""
    fake_st = FakeStreamlit()
    monkeypatch.setattr(dashboard, "st", fake_st)

    dashboard.render_log_solve(_sample_dashboard_data(), key_prefix="t")

    assert "Nothing left to solve" in " ".join(fake_st.caption_messages)
    assert fake_st.button_keys == []  # no per-row buttons were ever reached


def test_render_log_solve_shows_nothing_left_when_all_done(monkeypatch):
    fake_st = FakeStreamlit()
    monkeypatch.setattr(dashboard, "st", fake_st)

    data = _solve_form_data()
    data["problems"] = [p for p in data["problems"] if p["status"] == "Done"]

    dashboard.render_log_solve(data, key_prefix="t")

    assert "Nothing left to solve" in " ".join(fake_st.caption_messages)


def test_render_log_solve_expander_label_is_static(monkeypatch):
    """Regression guard: `st.expander` has no `key` param in this Streamlit
    version, so its open/closed state is tracked by its label text across
    reruns. A label that embeds a live count (e.g. "Log a solve (4
    remaining)") changes every time a solve is logged, which makes
    Streamlit treat it as a brand-new element and force it back to
    collapsed - the exact "have to reopen and re-search every time" bug
    reported after the count was added to the label. The count must live
    in a caption *inside* the expander instead."""
    fake_st = FakeStreamlit()
    monkeypatch.setattr(dashboard, "st", fake_st)

    dashboard.render_log_solve(_solve_form_data(), key_prefix="t")

    assert fake_st.expander_labels == ["✏️ Log a solve"]
    assert any("2 remaining" in m for m in fake_st.caption_messages)


def test_render_log_solve_renders_a_row_per_todo_problem(monkeypatch):
    """Every Todo problem gets its own row + button - no dropdown viewport
    to hide items behind (the bug this design replaced)."""
    fake_st = FakeStreamlit()
    monkeypatch.setattr(dashboard, "st", fake_st)

    dashboard.render_log_solve(_solve_form_data(), key_prefix="t")

    assert "t_solve_two_pointers_three_sum" in fake_st.button_keys
    assert "t_solve_sliding_window_max_sub" in fake_st.button_keys
    # The Done problem never gets a row/button.
    assert "t_solve_hash_map_two_sum" not in fake_st.button_keys
    blob = " ".join(fake_st.caption_messages)
    assert "3Sum" in blob
    assert "Sliding Window Maximum" in blob


def test_render_log_solve_search_filters_rows(monkeypatch):
    fake_st = FakeStreamlit(text_input_returns={"t_solve_search": "sliding"})
    monkeypatch.setattr(dashboard, "st", fake_st)

    dashboard.render_log_solve(_solve_form_data(), key_prefix="t")

    assert "t_solve_sliding_window_max_sub" in fake_st.button_keys
    assert "t_solve_two_pointers_three_sum" not in fake_st.button_keys


def test_render_log_solve_search_with_no_matches(monkeypatch):
    fake_st = FakeStreamlit(text_input_returns={"t_solve_search": "nonexistent"})
    monkeypatch.setattr(dashboard, "st", fake_st)

    dashboard.render_log_solve(_solve_form_data(), key_prefix="t")

    assert fake_st.button_keys == []
    assert "No matches" in " ".join(fake_st.caption_messages)


def test_render_log_solve_row_button_marks_solved_and_reruns(monkeypatch):
    fake_st = FakeStreamlit(
        button_returns={"t_solve_two_pointers_three_sum": True},
    )
    monkeypatch.setattr(dashboard, "st", fake_st)

    calls: dict[str, object] = {}

    def fake_mark_solved(quest_id, **kwargs):
        calls["quest_id"] = quest_id
        calls["kwargs"] = kwargs
        return SimpleNamespace(quest_id=quest_id, title="3Sum", milestone_awarded=None)

    monkeypatch.setattr(dashboard, "mark_solved", fake_mark_solved)

    dashboard.render_log_solve(_solve_form_data(), key_prefix="t")

    assert calls["quest_id"] == "two_pointers_three_sum"
    assert fake_st.rerun_calls == 1
    assert any("3Sum" in m for m in fake_st.toast_messages)


def test_render_log_solve_awards_milestone_toast(monkeypatch):
    fake_st = FakeStreamlit(
        button_returns={"t_solve_two_pointers_three_sum": True},
    )
    monkeypatch.setattr(dashboard, "st", fake_st)
    monkeypatch.setattr(
        dashboard,
        "mark_solved",
        lambda quest_id, **_kw: SimpleNamespace(
            quest_id=quest_id,
            title="3Sum",
            milestone_awarded={"description": "Mastered Two Pointers!"},
        ),
    )

    dashboard.render_log_solve(_solve_form_data(), key_prefix="t")

    assert any("Mastered Two Pointers!" in m for m in fake_st.toast_messages)


def test_render_log_solve_unknown_quest_shows_error_without_rerun(monkeypatch):
    fake_st = FakeStreamlit(
        button_returns={"t_solve_two_pointers_three_sum": True},
    )
    monkeypatch.setattr(dashboard, "st", fake_st)
    monkeypatch.setattr(dashboard, "mark_solved", lambda *_a, **_kw: None)

    dashboard.render_log_solve(_solve_form_data(), key_prefix="t")

    assert fake_st.error_messages
    assert fake_st.rerun_calls == 0


def test_render_log_solve_button_not_clicked_does_nothing(monkeypatch):
    fake_st = FakeStreamlit()
    monkeypatch.setattr(dashboard, "st", fake_st)
    called: list[object] = []
    monkeypatch.setattr(dashboard, "mark_solved", lambda *a, **k: called.append(1))

    dashboard.render_log_solve(_solve_form_data(), key_prefix="t")

    assert called == []
    assert fake_st.rerun_calls == 0


def test_render_log_solve_widget_keys_differ_by_prefix(monkeypatch):
    """Command Center and Practice Matrix each get their own key_prefix, so
    rendering both in the same script run never collides on widget keys."""
    fake_st = FakeStreamlit()
    monkeypatch.setattr(dashboard, "st", fake_st)

    dashboard.render_log_solve(_solve_form_data(), key_prefix="cc")
    dashboard.render_log_solve(_solve_form_data(), key_prefix="matrix")

    assert "cc_solve_two_pointers_three_sum" in fake_st.button_keys
    assert "matrix_solve_two_pointers_three_sum" in fake_st.button_keys


# =============================================================================
# Review any solved problem (not just due ones) from the Practice Matrix tab.
# =============================================================================


def _review_queue_data() -> dict:
    """A review_queue with one item in each urgency bucket - overdue,
    due_today, and upcoming (i.e. solved but not yet due). `render_review_list`
    must surface all three, unlike the Command Center's due-only queue card."""
    return {
        "review_queue": {
            "overdue": [
                {
                    "quest_id": "two_pointers_trapping_rain_water",
                    "pattern_id": "two_pointers",
                    "due_date": "2026-08-01",
                    "days_overdue": 7,
                    "review_count": 1,
                }
            ],
            "due_today": [
                {
                    "quest_id": "sliding_window_max_sub",
                    "pattern_id": "sliding_window",
                    "due_date": "2026-08-08",
                    "days_overdue": 0,
                    "review_count": 0,
                }
            ],
            "upcoming": [
                {
                    "quest_id": "hash_map_two_sum",
                    "pattern_id": "hash_map",
                    "due_date": "2026-08-13",
                    "days_overdue": -5,
                    "review_count": 2,
                }
            ],
        }
    }


def test_render_review_list_shows_nothing_solved_when_empty(monkeypatch):
    fake_st = FakeStreamlit()
    monkeypatch.setattr(dashboard, "st", fake_st)

    data: dict = {"review_queue": {"overdue": [], "due_today": [], "upcoming": []}}
    dashboard.render_review_list(data, key_prefix="t")

    assert "Nothing solved yet" in " ".join(fake_st.caption_messages)
    assert fake_st.button_keys == []


def test_render_review_list_expander_label_is_static(monkeypatch):
    """Same regression guard as the solve list - see
    test_render_log_solve_expander_label_is_static."""
    fake_st = FakeStreamlit()
    monkeypatch.setattr(dashboard, "st", fake_st)

    dashboard.render_review_list(_review_queue_data(), key_prefix="t")

    assert fake_st.expander_labels == ["🔁 Review a problem"]
    assert any("3 solved" in m for m in fake_st.caption_messages)


def test_render_review_list_renders_a_row_for_every_bucket(monkeypatch):
    """Unlike the Command Center's queue card, upcoming (not-yet-due) items
    get a row too - that's the whole point of this list."""
    fake_st = FakeStreamlit()
    monkeypatch.setattr(dashboard, "st", fake_st)

    dashboard.render_review_list(_review_queue_data(), key_prefix="t")

    assert "rev_ok_two_pointers_trapping_rain_water" in fake_st.button_keys
    assert "rev_ok_sliding_window_max_sub" in fake_st.button_keys
    assert "rev_ok_hash_map_two_sum" in fake_st.button_keys  # upcoming, not due
    blob = " ".join(fake_st.caption_messages)
    assert "overdue" in blob
    assert "due today" in blob
    assert "due in 5d" in blob


def test_render_review_list_search_filters_rows(monkeypatch):
    fake_st = FakeStreamlit(text_input_returns={"t_review_search": "sliding"})
    monkeypatch.setattr(dashboard, "st", fake_st)

    dashboard.render_review_list(_review_queue_data(), key_prefix="t")

    assert "rev_ok_sliding_window_max_sub" in fake_st.button_keys
    assert "rev_ok_hash_map_two_sum" not in fake_st.button_keys


def test_render_review_list_search_with_no_matches(monkeypatch):
    fake_st = FakeStreamlit(text_input_returns={"t_review_search": "nonexistent"})
    monkeypatch.setattr(dashboard, "st", fake_st)

    dashboard.render_review_list(_review_queue_data(), key_prefix="t")

    assert fake_st.button_keys == []
    assert "No matches" in " ".join(fake_st.caption_messages)


def test_render_review_list_pass_button_marks_reviewed_and_reruns(monkeypatch):
    fake_st = FakeStreamlit(
        button_returns={"rev_ok_hash_map_two_sum": True},
    )
    monkeypatch.setattr(dashboard, "st", fake_st)

    calls: dict[str, object] = {}

    def fake_mark_reviewed(quest_id, **kwargs):
        calls["quest_id"] = quest_id
        calls["success"] = kwargs.get("success")
        return SimpleNamespace(next_review_in_days=6)

    monkeypatch.setattr(dashboard, "mark_reviewed", fake_mark_reviewed)

    dashboard.render_review_list(_review_queue_data(), key_prefix="t")

    assert calls["quest_id"] == "hash_map_two_sum"
    assert calls["success"] is True
    assert fake_st.rerun_calls == 1


def test_render_review_list_fail_button_marks_reviewed_with_failure(monkeypatch):
    fake_st = FakeStreamlit(
        button_returns={"rev_no_hash_map_two_sum": True},
    )
    monkeypatch.setattr(dashboard, "st", fake_st)

    calls: dict[str, object] = {}

    def fake_mark_reviewed(quest_id, **kwargs):
        calls["success"] = kwargs.get("success")
        return SimpleNamespace(next_review_in_days=1)

    monkeypatch.setattr(dashboard, "mark_reviewed", fake_mark_reviewed)

    dashboard.render_review_list(_review_queue_data(), key_prefix="t")

    assert calls["success"] is False
    assert fake_st.rerun_calls == 1


def test_render_matrix_tab_includes_log_a_solve(monkeypatch):
    """render_log_solve is wired into the Practice Matrix tab too, so a
    solve can be logged next to the matrix it affects."""
    fake_st = FakeStreamlit()
    monkeypatch.setattr(dashboard, "st", fake_st)
    monkeypatch.setattr(dashboard, "render_practice_matrix", lambda _d: None)

    class FakeDB:
        def get_interview_date(self):
            return None

        def set_interview_date(self, *_args):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            pass

    from dsa_coach.storage import sync as sync_mod

    monkeypatch.setattr(sync_mod, "SyncDatabase", FakeDB)

    logged = []
    monkeypatch.setattr(
        dashboard, "render_log_solve", lambda _d, key_prefix: logged.append(key_prefix)
    )
    monkeypatch.setattr(
        dashboard,
        "render_review_list",
        lambda _d, key_prefix: None,
    )

    dashboard.render_matrix_tab(_sample_dashboard_data())

    assert logged == ["matrix"]


def test_render_activity_compact_orders_year_boundary_weeks_and_fixes_hover(
    monkeypatch,
):
    """Regression: W52 of prior year must come before W1 of next year,
    and hovertemplate must not double the 'W' prefix."""
    fake_st = FakeStreamlit()
    monkeypatch.setattr(dashboard, "st", fake_st)

    data = {
        "velocity": {
            "calendar_data": [
                {
                    "date": "2025-12-29",
                    "count": 2,
                    "weekday": "Mon",
                    "iso_year": 2025,
                    "iso_week": 52,
                },
                {
                    "date": "2026-01-01",
                    "count": 1,
                    "weekday": "Thu",
                    "iso_year": 2026,
                    "iso_week": 1,
                },
            ],
            "avg_per_week": 1.5,
            "power_day": "Mon",
        },
        "total_slice_problems": 10,
        "total_slice_completed": 3,
    }

    dashboard.render_activity_compact(data)

    assert fake_st.plotly_calls
    fig: Any = fake_st.plotly_calls[0]
    trace = fig.data[0]
    assert list(trace.x) == ["W52", "W1"]
    assert "W%{x}" not in trace.hovertemplate


def test_practice_matrix_escapes_html_in_problem_and_pattern_names(monkeypatch):
    """Problem and pattern names with < or > must be HTML-escaped in matrix markup."""
    fake_st = FakeStreamlit()
    monkeypatch.setattr(dashboard, "st", fake_st)

    data = _sample_dashboard_data()
    data["matrix"] = {
        "days": ["2026-05-29"],
        "patterns": [
            {
                "pattern": "binary_search",
                "pattern_name": "Search <O(log n)>",
                "done": 0,
                "total": 1,
                "problems": [
                    {
                        "name": "Find x < y",
                        "status": "todo",
                        "first_solved": None,
                        "cells": {},
                    }
                ],
            }
        ],
    }

    dashboard.render_practice_matrix(data)

    markup = "\n".join(fake_st.markdown_calls)
    assert "Search &lt;O(log n)&gt;" in markup
    assert "Find x &lt; y" in markup
