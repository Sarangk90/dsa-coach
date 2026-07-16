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


class FakeSessionState(dict):
    """Minimal stand-in for ``st.session_state`` (attribute + dict access)."""

    def __getattr__(self, name):
        try:
            return self[name]
        except KeyError as exc:
            raise AttributeError(name) from exc

    def __setattr__(self, name, value):
        self[name] = value


class FakeStreamlit:
    def __init__(
        self,
        select_values: list[str] | None = None,
        query_params: dict[str, str] | None = None,
    ):
        self.select_values = list(select_values or [])
        self.dataframes: list[list[dict]] = []
        self.info_messages: list[str] = []
        self.success_messages: list[str] = []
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

    def html(self, message: str, **_kwargs):
        self.html_calls.append(message)

    def caption(self, message: str, **_kwargs):
        self.caption_messages.append(message)

    def progress(self, value: float, text: str):
        self.progress_calls.append((value, text))

    def plotly_chart(self, fig, **_kwargs):
        self.plotly_calls.append(fig)

    def expander(self, *_args, **_kwargs):
        return DummyContext()

    def button(self, label, **_kwargs):
        self.button_calls.append(label)
        return False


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
