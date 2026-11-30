"""Google L6 Interview Prep Progress Dashboard.

A comprehensive Streamlit dashboard for tracking interview preparation.
Run with: streamlit run dsa_coach/web/dashboard.py
"""

from __future__ import annotations

from datetime import date, datetime
from pathlib import Path

import plotly.graph_objects as go
import streamlit as st

from dsa_coach.web.actions import mark_reviewed, mark_solved
from dsa_coach.web.data import (
    CURRICULUM_SOURCE_MODES,
    estimate_completion_weeks,
    get_dashboard_data,
    normalize_tab,
)
from dsa_coach.web.matrix_tooltips import (
    TOOLTIP_CSS,
    event_cell_tooltip_html,
    pattern_tooltip_html,
)
from dsa_coach.web.notes import load_notes_index, render_pattern_note

_NOTES_DIR = Path(__file__).resolve().parents[2] / "notes" / "Patterns"

# Page configuration
st.set_page_config(
    page_title="Google L6 DSA Dashboard",
    page_icon="🎯",
    layout="wide",
    initial_sidebar_state="collapsed",
)

# Compact CSS to reduce padding and margins
st.markdown(
    """
<style>
    /* Hide Streamlit header bar (Deploy button etc.) and pull content to top */
    [data-testid="stHeader"] { display: none !important; }
    .main .block-container {
        padding-top: 0.5rem;
        padding-bottom: 0rem;
        max-width: 100%;
    }
    /* Reduce header size */
    h1 { font-size: 1.5rem !important; margin-bottom: 0.5rem !important; }
    h2 { font-size: 1.2rem !important; margin-bottom: 0.3rem !important; }
    h3 { font-size: 1rem !important; margin-bottom: 0.2rem !important; }
    h4 { font-size: 0.9rem !important; margin-bottom: 0.2rem !important; }
    /* Reduce metric spacing */
    [data-testid="stMetric"] {
        padding: 0.3rem 0;
    }
    [data-testid="stMetricLabel"] { font-size: 0.75rem !important; }
    [data-testid="stMetricValue"] { font-size: 1.2rem !important; }
    /* Tighter dataframes */
    [data-testid="stDataFrame"] { font-size: 0.8rem; }
    /* Reduce column gaps */
    [data-testid="column"] { padding: 0 0.5rem; }
    /* Compact alerts */
    [data-testid="stAlert"] { padding: 0.3rem 0.5rem; margin: 0.2rem 0; }
    /* Smaller captions */
    .stCaption { font-size: 0.7rem !important; }
    /* Reduce expander padding */
    [data-testid="stExpander"] { margin-bottom: 0.3rem; }
</style>
""",
    unsafe_allow_html=True,
)


_CARD_HEIGHT = 480


def render_key_metrics(data: dict) -> None:
    """Headline status strip: countdown, readiness, solved, reviews due, streak.

    Shared by the Command Center and Practice Matrix tabs so both surface the
    same at-a-glance stats.
    """
    countdown = data.get("countdown")
    queue = data.get("review_queue", {"overdue": [], "due_today": [], "upcoming": []})
    due_now = len(queue["overdue"]) + len(queue["due_today"])

    cols = st.columns(5)
    with cols[0]:
        st.metric("Interview in", f"{countdown['days_left']}d" if countdown else "—")
    with cols[1]:
        st.metric("Readiness (est.)", f"{data.get('readiness_estimate', 0)}%")
    with cols[2]:
        st.metric(
            "Solved", f"{data.get('solved_total', 0)}/{data.get('total_problems', 0)}"
        )
    with cols[3]:
        st.metric("Reviews due", due_now)
    with cols[4]:
        st.metric("Streak", f"{data.get('streak', 0)}d")


def render_command_center(data: dict):
    """Single-view cockpit: metrics on top, then three side-by-side cards.

    Everything fits above the fold — the long review list is bounded inside a
    fixed-height, scrollable card instead of pushing the page down.
    """
    countdown = data.get("countdown")
    queue = data.get("review_queue", {"overdue": [], "due_today": [], "upcoming": []})
    overdue, due_today = queue["overdue"], queue["due_today"]

    render_key_metrics(data)

    if not countdown:
        st.warning(
            "Set your interview date in the Practice Matrix tab to see a countdown."
        )

    col_rev, col_prog, col_act = st.columns(3)

    # --- Card 1: review queue (bounded + scrollable) ---
    with col_rev, st.container(height=_CARD_HEIGHT, border=True):
        st.markdown(
            f"**Review queue** · 🔴 {len(overdue)} overdue · 🟠 {len(due_today)} today"
        )
        if not overdue and not due_today:
            st.success("Nothing overdue or due today — nice.")
        for r in overdue:
            name = r["quest_id"].replace("_", " ").title()
            label = f"🔴 {name} · {r['pattern_id']} — {r['days_overdue']}d overdue"
            _render_review_row(r["quest_id"], label)
        for r in due_today:
            name = r["quest_id"].replace("_", " ").title()
            label = f"🟠 {name} · {r['pattern_id']} — due today"
            _render_review_row(r["quest_id"], label)

    # --- Card 2: slice coverage + what to work on next ---
    with col_prog, st.container(height=_CARD_HEIGHT, border=True):
        # Slices are a fast_track-only construct, so the coverage bars only make
        # sense under the Fast Track (or All) lens — hide them for NeetCode.
        if data.get("source") != "neetcode_150":
            st.markdown("**Slice coverage**")
            for s in data.get("slices", []):
                total = s["total"] or 1
                st.progress(
                    s["completed"] / total,
                    text=f"S{s['slice']} {s['name']}: {s['completed']}/{s['total']}",
                )
            st.caption(
                "S1 Foundation · S2 Expansion · S3 Mastery (slice-tagged problems)"
            )
        st.markdown("**Focus next**")
        weak = sorted(data.get("patterns", []), key=lambda p: p["progress"])
        focus = [p for p in weak if not p.get("mastered", False)][:4]
        if focus:
            for p in focus:
                st.caption(
                    f"{p['pattern_name']} — {p['completed']}/{p['total']} "
                    f"({p['progress']}%)"
                )
        else:
            st.caption("All patterns mastered 🎉")

    # --- Card 3: activity ---
    with col_act, st.container(height=_CARD_HEIGHT, border=True):
        render_activity_compact(data)

    render_log_solve(data, key_prefix="cc")

    with st.expander("All patterns", expanded=False):
        render_pattern_table_compact(data)


def _render_review_row(quest_id: str, label: str) -> None:
    """One review-queue row: status caption + inline Pass/Fail buttons.

    Clicking either button records the review via `mark_reviewed` - the same
    service `record_review` (the agent tool) uses - then reruns so the queue
    reflects the write immediately (the page's data was fetched before this
    click, so nothing updates without a rerun).
    """
    caption_col, pass_col, fail_col = st.columns([6, 1, 1])
    with caption_col:
        st.caption(label)
    with pass_col:
        if st.button("✅", key=f"rev_ok_{quest_id}", help="Mark review passed"):
            outcome = mark_reviewed(quest_id, success=True)
            if outcome:
                st.toast(f"Review recorded — next in {outcome.next_review_in_days}d")
                st.rerun()
    with fail_col:
        if st.button("❌", key=f"rev_no_{quest_id}", help="Mark review failed"):
            outcome = mark_reviewed(quest_id, success=False)
            if outcome:
                st.toast(f"Recorded as a miss — next in {outcome.next_review_in_days}d")
                st.rerun()


def _review_queue_rows(queue: dict) -> list[dict]:
    """Flatten every urgency bucket into one list, tagged with its urgency.

    `review_queue`'s three buckets (overdue/due_today/upcoming) partition
    *every* completed quest by review due date, so their union is "every
    solved problem" - exactly what a proactive, not-just-due review list
    needs.
    """
    rows = []
    for urgency in ("overdue", "due_today", "upcoming"):
        for r in queue.get(urgency, []):
            rows.append({**r, "urgency": urgency})
    return rows


def _review_row_label(row: dict) -> str:
    """Urgency-aware caption for one proactive-review row."""
    name = row["quest_id"].replace("_", " ").title()
    pattern = row["pattern_id"]
    if row["urgency"] == "overdue":
        return f"🔴 {name} · {pattern} — {row['days_overdue']}d overdue"
    if row["urgency"] == "due_today":
        return f"🟠 {name} · {pattern} — due today"
    return f"🟢 {name} · {pattern} — due in {-row['days_overdue']}d"


_REVIEW_LIST_HEIGHT = 320


def render_review_list(data: dict, key_prefix: str) -> None:
    """A Pass/Fail row for every solved problem - not only ones due for review.

    The Command Center's review-queue card only surfaces overdue/due-today
    items (the "must do" set). This lists every completed problem so one can
    be reviewed proactively, ahead of its scheduled date. Reuses
    `_render_review_row` (identical Pass/Fail buttons, identical
    `mark_reviewed` call), so behavior matches the queue card exactly.

    NOTE: the expander's `label` must stay constant across reruns.
    `st.expander` has no `key` parameter in this Streamlit version, so its
    open/closed UI state is tracked by its label text; a label that embeds a
    live count (e.g. "Review a problem (89 solved)") changes every time a
    review is logged, making Streamlit treat it as a new element and
    force it back to collapsed. The count is shown as a caption inside
    instead, where it can change freely.
    """
    queue = data.get("review_queue", {"overdue": [], "due_today": [], "upcoming": []})
    rows = _review_queue_rows(queue)

    with st.expander("🔁 Review a problem", expanded=False):
        st.caption(f"{len(rows)} solved")
        if not rows:
            st.caption("Nothing solved yet — solve a problem first.")
            return

        query = (
            st.text_input(
                "Search",
                key=f"{key_prefix}_review_search",
                placeholder="Filter by problem or pattern name…",
                label_visibility="collapsed",
            )
            .strip()
            .lower()
        )
        visible = [
            r
            for r in rows
            if not query
            or query in r["quest_id"].replace("_", " ").lower()
            or query in r["pattern_id"].replace("_", " ").lower()
        ]

        if not visible:
            st.caption("No matches.")
            return

        with st.container(height=_REVIEW_LIST_HEIGHT, border=True):
            for r in visible:
                _render_review_row(r["quest_id"], _review_row_label(r))


_SOLVE_LIST_HEIGHT = 320


def render_log_solve(data: dict, key_prefix: str) -> None:
    """A "mark solved" row for every problem not yet marked Done.

    Lives in a collapsed expander next to the read-only view it affects
    (Command Center and Practice Matrix each get their own, via
    `key_prefix`, so widget keys never collide). Each Todo problem gets its
    own row + button inside a scrollable, bounded list, so every remaining
    problem is always reachable. A search box narrows the list for large
    curricula (e.g. NeetCode 150's ~80 problems).

    NOTE: the expander's `label` must stay constant across reruns - see the
    identical note on `render_review_list` above.

    Problems without a `problem_id` are skipped (real dashboard data always
    carries one - see `get_all_problems_with_status` - this guards older
    fixtures/callers rather than crashing on a missing key).
    """
    todo = [
        p
        for p in data.get("problems", [])
        if p.get("status") == "Todo" and p.get("problem_id")
    ]
    with st.expander("✏️ Log a solve", expanded=False):
        st.caption(f"{len(todo)} remaining")
        if not todo:
            st.caption("Nothing left to solve — every problem is marked Done.")
            return

        query = (
            st.text_input(
                "Search",
                key=f"{key_prefix}_solve_search",
                placeholder="Filter by problem or pattern name…",
                label_visibility="collapsed",
            )
            .strip()
            .lower()
        )
        visible = [
            p
            for p in todo
            if not query
            or query in p["problem_name"].lower()
            or query in p["pattern_name"].lower()
        ]

        if not visible:
            st.caption("No matches.")
            return

        with st.container(height=_SOLVE_LIST_HEIGHT, border=True):
            for p in visible:
                _render_solve_row(p, key_prefix)


def _render_solve_row(problem: dict, key_prefix: str) -> None:
    """One "log a solve" row: problem/pattern name + an inline Mark-solved button.

    Clicking the button records the solve via `mark_solved` - the same
    service `complete_quest` (the agent tool) uses - then reruns so the row
    disappears (now Done) and every dependent view (matrix, streak,
    readiness) reflects the write immediately.
    """
    quest_id = problem["problem_id"]
    name_col, btn_col = st.columns([6, 1])
    with name_col:
        st.caption(f"{problem['problem_name']} · {problem['pattern_name']}")
    with btn_col:
        if st.button("✅", key=f"{key_prefix}_solve_{quest_id}", help="Mark solved"):
            outcome = mark_solved(quest_id)
            if outcome is None:
                st.error(f"Couldn't find '{quest_id}' in the curriculum.")
            else:
                st.toast(f"✅ {outcome.title} marked solved!")
                if outcome.milestone_awarded:
                    st.toast(f"🏆 {outcome.milestone_awarded['description']}")
                st.rerun()


_CELL_GLYPH = {
    "first": "🟩",
    "review_pass": "🟦",
    "review_fail": "🟧",
}
_STATUS_DOT = {
    "overdue": "🔴",
    "due_today": "🟠",
    "ok": "🟢",
    "todo": "⬜",
}


def _fmt_short_date(iso: str | None) -> str:
    """Format an ISO date as 'Mon DD', or an em dash when absent."""
    if not iso:
        return "—"
    try:
        return date.fromisoformat(iso).strftime("%b %d")
    except ValueError:
        return iso


# Light-theme palette (kept as the historical default). The dark variant below
# mirrors every key so the HTML matrix stays readable on both Streamlit themes.
_PALETTE_LIGHT = {
    "solve": "#2a7a43",  # green  — first solves
    "review": "#2563a8",  # blue   — review events
    "planned": "#b07820",  # amber  — scheduled (◌)
    "muted": "#ccc",  # zero / empty marker
    "sep": "#aaa",  # the "/" between solve and review counts
    "dim": "#888",  # secondary labels
    "dim_date": "#666",  # solved-date text
    "tag_fg": "#555",  # slice tag text
    "totals_bg": "#f6f6f6",
    "today_bg": "#fffbee",
    "future_bg": "#f4f4ff",
    "pat_bg": "#eef2f8",
    "tag_bg": "#e8e8e8",
    "border": "#eee",
    "border_strong": "#ddd",
}

# Dark-theme palette. Backgrounds use translucent white so they tint the active
# Streamlit dark background instead of painting opaque light blocks; accent text
# is brightened so green/blue/amber stay legible on a dark surface.
_PALETTE_DARK = {
    "solve": "#5fcf80",
    "review": "#6db3f2",
    "planned": "#e0a44a",
    "muted": "#5a5f6a",
    "sep": "#6b7280",
    "dim": "#9aa0aa",
    "dim_date": "#9aa0aa",
    "tag_fg": "#cfd3da",
    "totals_bg": "rgba(255,255,255,0.04)",
    "today_bg": "rgba(255,210,60,0.14)",
    "future_bg": "rgba(110,140,255,0.12)",
    "pat_bg": "rgba(255,255,255,0.07)",
    "tag_bg": "rgba(255,255,255,0.10)",
    "border": "rgba(255,255,255,0.10)",
    "border_strong": "rgba(255,255,255,0.20)",
}


def _matrix_palette() -> dict[str, str]:
    """Return the colour palette matching the active Streamlit theme.

    Falls back to the light palette when the theme is unknown (e.g. outside a
    running script context), preserving the original appearance.
    """
    theme = getattr(getattr(st, "context", None), "theme", None)
    theme_type = getattr(theme, "type", None)
    return _PALETTE_DARK if theme_type == "dark" else _PALETTE_LIGHT


def _column_bg(d: str, today_key: str, pal: dict[str, str]) -> str:
    """Return the column background tint for a given day.

    Today and future columns get distinct tints so the whole column reads as a
    vertical stripe; past days stay untinted. Returns a ``background:...;`` CSS
    fragment (or an empty string for past days).
    """
    if d == today_key:
        return f"background:{pal['today_bg']};"
    if d > today_key:
        return f"background:{pal['future_bg']};"
    return ""


def _totals_cell_html(d: str, stats: dict, today_key: str, pal: dict[str, str]) -> str:
    """HTML for one day column in the totals row.

    Past/today: green solve count / blue italic review count.
    Future:     amber italic ◌N for planned reviews (or muted dot).

    The today/future column tint takes precedence over the neutral totals
    background so the highlighted column stays continuous through this row.
    """
    s = stats[d]
    if d <= today_key:
        parts = []
        if s["solves"]:
            parts.append(
                f'<span style="color:{pal["solve"]};font-weight:bold">{s["solves"]}</span>'
            )
        if s["reviews"]:
            parts.append(
                f'<span style="color:{pal["review"]};font-style:italic">{s["reviews"]}</span>'
            )
        inner = (
            f' <span style="color:{pal["sep"]}">/</span> '.join(parts)
            if parts
            else f'<span style="color:{pal["muted"]}">·</span>'
        )
    else:
        if s["planned"]:
            inner = f'<span style="color:{pal["planned"]};font-style:italic">◌{s["planned"]}</span>'
        else:
            inner = f'<span style="color:{pal["muted"]}">·</span>'
    col_bg = _column_bg(d, today_key, pal) or f"background:{pal['totals_bg']};"
    return (
        f'<td style="text-align:center;font-size:0.8rem;padding:3px 4px;'
        f'{col_bg}">{inner}</td>'
    )


def _matrix_colgroup(days: list[str]) -> str:
    """Shared ``<colgroup>`` so the header and every pattern table align.

    Under ``table-layout:fixed`` these widths are authoritative, so giving each
    separate table the same colgroup keeps the day-columns lined up vertically.
    The Problem column has no explicit width, so it flexes to fill the rest.
    """
    day_cols = '<col style="width:32px">' * len(days)
    return (
        "<colgroup>"
        '<col style="width:22px">'  # status dot
        '<col style="width:200px">'  # problem name (fixed; wraps via word-break)
        '<col style="width:46px">'  # solved date
        '<col style="width:46px">'  # due date
        f"{day_cols}</colgroup>"
    )


def _pattern_summary_html(pat: dict, pal: dict[str, str]) -> str:
    """Clickable ``<summary>`` bar: pattern name + done/total coverage badge.

    Mirrors the old colspan section-header row, but as the disclosure control of
    a ``<details>`` block so the whole pattern can be collapsed with one click.
    """
    done = pat.get("done", 0)
    total = pat.get("total", 0)
    ratio = done / total if total else 0.0
    if total and done == total:
        count_color = pal["solve"]
    elif done == 0:
        count_color = pal["dim"]
    else:
        count_color = pal["planned"]
    filled = round(ratio * 5)
    bar = "█" * filled + "░" * (5 - filled)
    count_html = (
        f'<span style="font-weight:600;color:{count_color};font-size:0.74rem;'
        f'font-family:monospace;margin-left:8px">{bar} {done}/{total}</span>'
    )
    tooltip = pattern_tooltip_html(pat)
    trigger_open = '<span class="dsa-tt">' if tooltip else ""
    trigger_close = "</span>" if tooltip else ""
    return (
        f'<summary style="background:{pal["pat_bg"]};padding:4px 8px;cursor:pointer;'
        f"font-weight:bold;font-size:0.84rem;border-bottom:1px solid {pal['border']};"
        'list-style-position:inside;user-select:none">'
        f"{trigger_open}{pat['pattern_name']}{count_html}{tooltip}{trigger_close}"
        "</summary>"
    )


def _problem_row_html(
    prob: dict,
    days: list[str],
    today_key: str,
    pal: dict[str, str],
    td: str,
    day_w: str,
    date_w: str,
) -> str:
    """Render one problem as a ``<tr>`` (status, name, dates, per-day cells)."""
    dot = _STATUS_DOT.get(prob["status"], "⬜")
    slice_num = prob.get("slice", 0)
    slice_tag = (
        f' <span style="display:inline;font-size:0.68rem;font-weight:600;'
        f"background:{pal['tag_bg']};padding:1px 3px;border-radius:2px;"
        f'font-family:monospace;color:{pal["tag_fg"]}">S{slice_num}</span>'
        if slice_num
        else ""
    )
    solved = _fmt_short_date(prob.get("first_solved"))
    next_rev = _fmt_short_date(prob.get("next_review_date"))
    next_rev_key = prob.get("next_review_date")
    lc_url = prob.get("leetcode_url", "")
    if lc_url:
        name_html = (
            f'<a href="{lc_url}" target="_blank" rel="noopener noreferrer" '
            f'style="color:inherit;text-decoration:none;" '
            f"onmouseover=\"this.style.textDecoration='underline'\" "
            f"onmouseout=\"this.style.textDecoration='none'\">"
            f"{prob['name']}</a>"
        )
    else:
        name_html = prob["name"]

    day_tds: list[str] = []
    for d in days:
        col_bg = _column_bg(d, today_key, pal)
        if d in prob["cells"]:
            glyph = _CELL_GLYPH.get(prob["cells"][d], "")
            event = prob.get("cell_events", {}).get(d)
            cell_inner = (
                f'<span class="dsa-tt">{glyph}'
                f"{event_cell_tooltip_html(event, prob.get('mistakes', []))}</span>"
                if event
                else glyph
            )
            day_tds.append(
                f'<td style="{td}{day_w}{col_bg}text-align:center;font-size:0.88rem">{cell_inner}</td>'
            )
        elif next_rev_key and d == next_rev_key:
            day_tds.append(
                f'<td style="{td}{day_w}{col_bg}text-align:center;font-size:0.9rem;color:{pal["planned"]}">◌</td>'
            )
        else:
            day_tds.append(f'<td style="{td}{day_w}{col_bg}"></td>')

    return (
        "<tr>"
        f'<td style="{td}text-align:center">{dot}</td>'
        f'<td style="{td}font-size:0.8rem;word-break:break-word">{name_html}{slice_tag}</td>'
        f'<td style="{td}{date_w}text-align:center;font-size:0.74rem;color:{pal["dim_date"]}">{solved}</td>'
        f'<td style="{td}{date_w}text-align:center;font-size:0.74rem;color:{pal["review"]}">{next_rev}</td>'
        + "".join(day_tds)
        + "</tr>"
    )


def render_practice_matrix(data: dict):
    """Render the problem × day grid, one collapsible block per pattern.

    - Each pattern is a ``<details open>`` block whose ``<summary>`` header can
      be clicked to collapse/expand it (handy for hiding patterns you're not
      focusing on). All blocks share a ``<colgroup>`` so columns stay aligned.
    - **Next Review** column: spaced-rep due date per problem (blue text).
    - **◌** in the exact future day column where the next review lands (amber).
    - **Totals row** (below headers): per-day velocity split by colour —
        🟢 green = new solves, 🔵 blue italic = reviews, amber ◌N = planned.
    """
    matrix = data.get("matrix", {"days": [], "patterns": []})
    days = matrix["days"]
    patterns = matrix["patterns"]
    if not days:
        st.info("No data yet — solve a problem to start the matrix.")
        return

    today_key = date.today().isoformat()
    pal = _matrix_palette()

    # --- Per-day breakdown: solves, reviews, planned ---
    daily_stats: dict[str, dict[str, int]] = {
        d: {"solves": 0, "reviews": 0, "planned": 0} for d in days
    }
    for pat in patterns:
        for prob in pat["problems"]:
            for d, event in prob["cells"].items():
                if d in daily_stats:
                    if event == "first":
                        daily_stats[d]["solves"] += 1
                    else:
                        daily_stats[d]["reviews"] += 1
            nrd = prob.get("next_review_date")
            if nrd and nrd in daily_stats:
                daily_stats[nrd]["planned"] += 1

    # Shared CSS snippets
    _TD = f"padding:2px 4px;border-bottom:1px solid {pal['border']};vertical-align:middle;"  # noqa: N806
    _TH = f"padding:3px 4px;border-bottom:2px solid {pal['border_strong']};text-align:center;font-size:0.76rem;white-space:nowrap;"  # noqa: N806
    _DAY_W = "width:32px;"  # noqa: N806
    _DATE_W = "width:46px;"  # noqa: N806

    colgroup = _matrix_colgroup(days)
    table_open = (
        '<table style="border-collapse:collapse;width:100%;'
        'table-layout:fixed;font-family:inherit">'
    )

    # ── Header table (day labels + daily totals) — stays visible above the
    #    collapsible pattern blocks and shares their colgroup for alignment. ──
    header_ths = [
        f'<th style="{_TH}width:22px"></th>',
        f'<th style="{_TH}text-align:left">Problem</th>',
        f'<th style="{_TH}">Solved</th>',
        f'<th style="{_TH}">Due</th>',
    ]
    for d in days:
        dd = d[8:10]
        bg = _column_bg(d, today_key, pal)
        if d == today_key:
            label = f"<b>{dd}</b>"
        elif d > today_key:
            label = f"<i>{dd}</i>"
        else:
            label = dd
        header_ths.append(f'<th style="{_TH}{_DAY_W}{bg}">{label}</th>')
    header_row = "<tr>" + "".join(header_ths) + "</tr>"

    totals_tds = [
        f'<td style="{_TD}"></td>',
        f'<td style="{_TD}font-size:0.76rem;color:{pal["dim"]};font-style:italic">Daily totals</td>',
        f'<td style="{_TD}"></td>',
        f'<td style="{_TD}font-size:0.72rem;text-align:center;color:{pal["dim"]}">'
        f'<b style="color:{pal["solve"]}">S</b> / <i style="color:{pal["review"]}">R</i></td>',
    ]
    for d in days:
        totals_tds.append(_totals_cell_html(d, daily_stats, today_key, pal))
    totals_row = (
        f'<tr style="border-bottom:2px solid {pal["border_strong"]}">'
        + "".join(totals_tds)
        + "</tr>"
    )
    header_table = (
        table_open + colgroup + "<thead>" + header_row + totals_row + "</thead></table>"
    )

    # ── One collapsible <details> per pattern (expanded by default) ──────────
    pattern_blocks: list[str] = []
    for pat in patterns:
        rows = "".join(
            _problem_row_html(prob, days, today_key, pal, _TD, _DAY_W, _DATE_W)
            for prob in pat["problems"]
        )
        pattern_blocks.append(
            '<details open style="margin:0">'
            + _pattern_summary_html(pat, pal)
            + table_open
            + colgroup
            + "<tbody>"
            + rows
            + "</tbody></table>"
            + "</details>"
        )

    # Min width keeps columns from crushing; the wrapper scrolls horizontally
    # as one unit so the header and every pattern table stay aligned. Matches
    # the fixed colgroup widths: 22 (status) + 200 (problem) + 46 + 46 + 32/day.
    min_w = 314 + 32 * len(days)
    matrix_html = (
        '<div style="overflow-x:auto;margin-top:0.5rem">'
        f'<div style="min-width:{min_w}px">'
        + header_table
        + "".join(pattern_blocks)
        + "</div></div>"
    )
    st.markdown(TOOLTIP_CSS + matrix_html, unsafe_allow_html=True)
    st.caption(
        f"Columns: {_fmt_short_date(days[0])} → {_fmt_short_date(days[-1])} "
        f"(shaded bold = today · shaded italic = future 7 days). "
        f"Click a pattern header to collapse/expand it. "
        f"Totals row: "
        f"\u2022 {chr(0x2588)} green = new solves  "
        f"\u2022 italic blue = reviews  "
        f"\u2022 amber ◌N = planned reviews"
    )
    st.caption(
        "🟩 first solve · 🟦 review pass · 🟧 review fail · "
        f"<span style='color:{pal['planned']}'>◌</span> scheduled · "
        "🔴 overdue · 🟠 due today · 🟢 ok · ⬜ not started",
        unsafe_allow_html=True,
    )


def render_matrix_header(data: dict) -> None:
    """Single row: 5 key metrics + refresh button + last-loaded time + date picker.

    Merges the headline stats and the control bar into one horizontal strip so
    nothing wraps to a second row.  Column weights give metrics 75 % of the width
    and controls the remaining 25 %.
    """
    from dsa_coach.storage.sync import SyncDatabase

    countdown = data.get("countdown")
    queue = data.get("review_queue", {"overdue": [], "due_today": [], "upcoming": []})
    due_now = len(queue["overdue"]) + len(queue["due_today"])

    m1, m2, m3, m4, m5, ctrl_col, date_col = st.columns([3, 3, 3, 3, 3, 3, 2])
    with m1:
        st.metric("Interview in", f"{countdown['days_left']}d" if countdown else "—")
    with m2:
        st.metric("Readiness (est.)", f"{data.get('readiness_estimate', 0)}%")
    with m3:
        st.metric(
            "Solved", f"{data.get('solved_total', 0)}/{data.get('total_problems', 0)}"
        )
    with m4:
        st.metric("Reviews due", due_now)
    with m5:
        st.metric("Streak", f"{data.get('streak', 0)}d")
    with ctrl_col:
        btn_inner, ts_inner = st.columns([1, 3])
        with btn_inner:
            st.button("🔄", help="Reload the latest data from coach.db")
        with ts_inner:
            st.caption(f"Last loaded {datetime.now():%H:%M:%S}")
    with date_col, SyncDatabase() as db:
        current = db.get_interview_date()
        default = date.fromisoformat(current) if current else None
        picked = st.date_input(
            "Interview date", value=default, label_visibility="collapsed"
        )
        if picked and (current is None or picked.isoformat() != current):
            db.set_interview_date("default", picked.isoformat())


def render_matrix_tab(data: dict):
    """Second tab: single-row header (metrics + controls) + matrix."""
    render_matrix_header(data)
    render_log_solve(data, key_prefix="matrix")
    render_review_list(data, key_prefix="matrix")
    render_practice_matrix(data)


def render_notes_tab() -> None:
    """Third dashboard tab: browse and render generated pattern notes."""
    entries = load_notes_index(_NOTES_DIR)
    if not entries:
        st.info("No notes yet — run: python scripts/generate_pattern_notes.py --apply")
        return

    names = [e["display_name"] for e in entries]
    selected = st.selectbox("Pattern", names, label_visibility="collapsed")
    entry = next(e for e in entries if e["display_name"] == selected)
    render_pattern_note(entry["path"])


_TAB_LABELS = ["Command Center", "Practice Matrix", "Pattern Notes"]
_SOURCE_LABELS = list(CURRICULUM_SOURCE_MODES)
_DEFAULT_SOURCE_LABEL = "Fast Track"


def main():
    """Main dashboard entry point.

    The active view and curriculum lens are held in ``st.session_state`` and
    mirrored to the URL query string (``?tab=...&source=...``) so a browser
    refresh restores the same state. ``st.tabs`` can't do this (it has no
    server-controllable selection), so we use ``st.segmented_control`` and
    render the matching view ourselves.
    """
    if "active_tab" not in st.session_state:
        st.session_state.active_tab = normalize_tab(
            st.query_params.get("tab"), _TAB_LABELS
        )
    if "active_source" not in st.session_state:
        st.session_state.active_source = normalize_tab(
            st.query_params.get("source"), _SOURCE_LABELS, default=_DEFAULT_SOURCE_LABEL
        )

    def _persist_tab() -> None:
        st.query_params["tab"] = st.session_state.active_tab

    def _persist_source() -> None:
        st.query_params["source"] = st.session_state.active_source

    st.title("Google L6 Interview Prep")

    source_label = (
        st.segmented_control(
            "Curriculum",
            _SOURCE_LABELS,
            key="active_source",
            on_change=_persist_source,
            label_visibility="collapsed",
        )
        or _DEFAULT_SOURCE_LABEL
    )
    source_mode = CURRICULUM_SOURCE_MODES.get(source_label, "fast_track")

    data = get_dashboard_data(source=source_mode)

    selected = st.segmented_control(
        "View",
        _TAB_LABELS,
        key="active_tab",
        on_change=_persist_tab,
        label_visibility="collapsed",
    )

    if selected == "Practice Matrix":
        render_matrix_tab(data)
    elif selected == "Pattern Notes":
        render_notes_tab()
    else:
        render_command_center(data)


def render_compact_stats(data: dict):
    """Render compact stats row at the top."""
    cols = st.columns(6)

    # Foundation
    with cols[0]:
        st.metric("Foundation", f"{data['foundation']['completed']} done")

    # Slice progress
    total = data["total_slice_problems"]
    done = data["total_slice_completed"]
    pct = int(done / total * 100) if total > 0 else 0
    with cols[1]:
        st.metric("Slices", f"{done}/{total}", delta=f"{pct}%")

    # Readiness status
    with cols[2]:
        if data["slices"][0]["completed"] == data["slices"][0]["total"]:
            readiness = (
                "85%"
                if data["slices"][1]["completed"] == data["slices"][1]["total"]
                else "70%"
            )
        else:
            readiness = f"{pct}%"
        st.metric("Readiness", readiness)

    # Velocity
    with cols[3]:
        st.metric("Pace", f"{data['velocity']['avg_per_week']}/wk")

    # Due reviews
    with cols[4]:
        due_count = len(data["due_reviews"])
        st.metric("Due", due_count, delta="⚠️" if due_count > 5 else None)

    # Streak
    with cols[5]:
        st.metric("Streak", f"{data['streak']}d")


def render_slice_progress_compact(data: dict):
    """Render compact slice progress as single row."""
    cols = st.columns(3)
    slice_colors = ["🟢", "🔵", "🟣"]

    for i, (col, slice_data) in enumerate(zip(cols, data["slices"], strict=True)):
        with col:
            pct = (
                slice_data["completed"] / slice_data["total"]
                if slice_data["total"] > 0
                else 0
            )
            label = f"{slice_colors[i]} S{slice_data['slice']}: {slice_data['name']}"
            st.progress(
                pct,
                text=f"{label} — {slice_data['completed']}/{slice_data['total']} ({slice_data['readiness_pct']}% ready)",
            )


def render_pattern_table_compact(data: dict):
    """Render compact pattern progress table."""
    st.markdown("**Patterns**")

    patterns = data["patterns"]
    table_data = []
    for p in patterns:
        bar = "█" * (p["progress"] // 20) + "░" * (5 - p["progress"] // 20)
        icon = (
            "✅"
            if p["status"] == "MASTERED"
            else "⚠️"
            if p["is_critical_gap"]
            else "🔄"
            if p["status"] == "In Progress"
            else "⬜"
        )
        table_data.append(
            {
                "Pattern": p["pattern_name"][:15],
                "Progress": f"{bar} {p['progress']}%",
                "Done": f"{p['completed']}/{p['total']}",
                "": icon,
            }
        )

    st.dataframe(table_data, use_container_width=True, hide_index=True, height=200)

    critical_gaps = [p for p in patterns if p["is_critical_gap"]]
    if critical_gaps:
        st.caption(f"⚠️ Gaps: {', '.join(p['pattern_name'] for p in critical_gaps)}")


def render_due_reviews_compact(data: dict):
    """Render compact due reviews."""
    st.markdown("**Due Reviews**")

    due = data["due_reviews"]
    if not due:
        st.success("None due!")
        return

    # Show as compact list
    for review in due[:6]:
        name = review["quest_id"].replace("_", " ").title()[:25]
        st.caption(f"• {name} ({review['days_since']}d)")

    if len(due) > 6:
        st.caption(f"...+{len(due) - 6} more")


def render_activity_compact(data: dict):
    """Render compact activity heatmap."""
    st.markdown("**Activity (6 weeks)**")

    calendar_data = data["velocity"]["calendar_data"]
    if not calendar_data:
        st.info("No data yet")
        return

    # Build heatmap
    calendar_weeks: dict[int, dict[str, int]] = {}
    for entry in calendar_data:
        week = entry["iso_week"]
        if week not in calendar_weeks:
            calendar_weeks[week] = {
                "Mon": 0,
                "Tue": 0,
                "Wed": 0,
                "Thu": 0,
                "Fri": 0,
                "Sat": 0,
                "Sun": 0,
            }
        calendar_weeks[week][entry["weekday"]] = entry["count"]

    week_labels = [f"W{w}" for w in sorted(calendar_weeks.keys())]
    days = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    z_data = [
        [calendar_weeks[w].get(day, 0) for w in sorted(calendar_weeks.keys())]
        for day in days
    ]

    # Anchor the scale at 0 so empty days render light (not a misleading solid
    # green block when there has been no recent activity).
    max_count = max((max(row) for row in z_data), default=0)
    fig = go.Figure(
        data=go.Heatmap(
            z=z_data,
            x=week_labels,
            y=days,
            zmin=0,
            zmax=max(1, max_count),
            xgap=2,
            ygap=2,
            colorscale=[
                [0, "#ebedf0"],
                [0.25, "#9be9a8"],
                [0.5, "#40c463"],
                [0.75, "#30a14e"],
                [1, "#216e39"],
            ],
            showscale=False,
            hovertemplate="%{y} W%{x}: %{z}<extra></extra>",
        )
    )
    fig.update_layout(
        height=180, margin={"l": 40, "r": 10, "t": 10, "b": 10}, xaxis={"side": "top"}
    )
    st.plotly_chart(fig, use_container_width=True)
    st.caption("Each cell = a day · darker = more solved · light = none")

    if max_count == 0:
        st.caption("No problems solved in the last 6 weeks.")

    # Projections inline
    remaining = data["total_slice_problems"] - data["total_slice_completed"]
    if remaining > 0 and data["velocity"]["avg_per_week"]:
        weeks_est = estimate_completion_weeks(
            remaining, data["velocity"]["avg_per_week"]
        )
        best = data["velocity"]["power_day"]
        suffix = f" | Best day: {best}" if best else ""
        st.caption(f"Est. {weeks_est} weeks @ current pace{suffix}")


def render_problem_table(data: dict):
    """Render the filterable problem table with inline filters."""
    problems = data["problems"]

    # Inline filters
    col1, col2, col3, col4 = st.columns([1, 1, 1, 2])
    with col1:
        slice_filter = st.selectbox(
            "Slice",
            ["All", "S1", "S2", "S3", "Foundation"],
            key="slice_f",
            label_visibility="collapsed",
        )
    with col2:
        pattern_ids = ["All"] + list({p["pattern_id"] for p in data["patterns"]})
        pattern_filter = st.selectbox(
            "Pattern", pattern_ids, key="pattern_f", label_visibility="collapsed"
        )
    with col3:
        status_filter = st.selectbox(
            "Status",
            ["All", "Done", "Todo"],
            key="status_f",
            label_visibility="collapsed",
        )

    # Apply filters
    if slice_filter == "S1":
        problems = [p for p in problems if p["slice"] == 1]
    elif slice_filter == "S2":
        problems = [p for p in problems if p["slice"] == 2]
    elif slice_filter == "S3":
        problems = [p for p in problems if p["slice"] == 3]
    elif slice_filter == "Foundation":
        problems = [p for p in problems if p["slice"] == 0]

    if pattern_filter != "All":
        problems = [p for p in problems if p["pattern_id"] == pattern_filter]

    if status_filter != "All":
        problems = [p for p in problems if p["status"] == status_filter]

    # Compact table
    table_data = []
    for i, p in enumerate(problems, 1):
        icon = "✅" if p["status"] == "Done" else "⬜"
        table_data.append(
            {
                "#": i,
                "Problem": p["problem_name"],
                "Pattern": p["pattern_name"][:12],
                "S": p["slice"] if p["slice"] > 0 else "-",
                "D": p["difficulty"][0].upper(),
                "": icon,
            }
        )

    if table_data:
        st.dataframe(table_data, use_container_width=True, hide_index=True, height=300)
    else:
        st.info("No problems match filters")


if __name__ == "__main__":
    main()
