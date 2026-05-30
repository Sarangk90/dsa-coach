"""Google L6 Interview Prep Progress Dashboard.

A comprehensive Streamlit dashboard for tracking interview preparation.
Run with: streamlit run dsa_coach/web/dashboard.py
"""

from __future__ import annotations

from datetime import date

import plotly.graph_objects as go
import streamlit as st

from dsa_coach.web.data import estimate_completion_weeks, get_dashboard_data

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
    /* Reduce main container padding */
    .main .block-container {
        padding-top: 1rem;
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


def render_command_center(data: dict):
    """Single-view cockpit: metrics on top, then three side-by-side cards.

    Everything fits above the fold — the long review list is bounded inside a
    fixed-height, scrollable card instead of pushing the page down.
    """
    countdown = data.get("countdown")
    queue = data.get("review_queue", {"overdue": [], "due_today": [], "upcoming": []})
    overdue, due_today = queue["overdue"], queue["due_today"]
    due_now = len(overdue) + len(due_today)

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
            st.caption(f"🔴 {name} · {r['pattern_id']} — {r['days_overdue']}d overdue")
        for r in due_today:
            name = r["quest_id"].replace("_", " ").title()
            st.caption(f"🟠 {name} · {r['pattern_id']} — due today")

    # --- Card 2: slice coverage + what to work on next ---
    with col_prog, st.container(height=_CARD_HEIGHT, border=True):
        st.markdown("**Slice coverage**")
        for s in data.get("slices", []):
            total = s["total"] or 1
            st.progress(
                s["completed"] / total,
                text=f"S{s['slice']} {s['name']}: {s['completed']}/{s['total']}",
            )
        st.caption("S1 Foundation · S2 Expansion · S3 Mastery (slice-tagged problems)")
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

    with st.expander("All patterns", expanded=False):
        render_pattern_table_compact(data)


def render_interview_date_picker():
    """Date picker that persists the interview date via SyncDatabase."""
    from dsa_coach.storage.sync import SyncDatabase

    with SyncDatabase() as db:
        current = db.get_interview_date()
        default = date.fromisoformat(current) if current else None
        picked = st.date_input("Interview date", value=default)
        if picked and (current is None or picked.isoformat() != current):
            db.set_interview_date("default", picked.isoformat())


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


def render_practice_matrix(data: dict):
    """Render the problem x day grid as a markdown table."""
    matrix = data.get("matrix", {"days": [], "patterns": []})
    days = matrix["days"]
    if not days:
        st.info("No data yet — solve a problem to start the matrix.")
        return

    day_labels = [d[8:10] for d in days]  # day-of-month
    day_labels[-1] = f"**{day_labels[-1]}**"  # today
    header = "| | Problem | Solved | " + " | ".join(day_labels) + " |"
    sep = "|---|---|---|" + "|".join(["---"] * len(days)) + "|"
    lines = [header, sep]

    blanks = " | ".join([""] * (len(days) + 1))  # +1 for the Solved column
    for pat in matrix["patterns"]:
        lines.append(f"| | **{pat['pattern_name']}** | {blanks} |")
        for prob in pat["problems"]:
            dot = _STATUS_DOT.get(prob["status"], "⬜")
            slice_num = prob.get("slice", 0)
            slice_tag = f" `S{slice_num}`" if slice_num else ""
            solved = _fmt_short_date(prob.get("first_solved"))
            cells = [_CELL_GLYPH.get(prob["cells"].get(d, ""), "") for d in days]
            lines.append(
                f"| {dot} | {prob['name']}{slice_tag} | {solved} | "
                + " | ".join(cells)
                + " |"
            )

    st.markdown("\n".join(lines))
    st.caption(
        f"Day columns = {_fmt_short_date(days[0])} → {_fmt_short_date(days[-1])} "
        f"(**{days[-1][8:10]}** = today). 'Solved' = first-solve date "
        "(problems solved before this window show no day-cells but keep their dot)."
    )
    st.caption(
        "🟩 first solve · 🟦 review pass · 🟧 review fail · "
        "🔴 overdue · 🟠 due today · 🟢 ok · ⬜ not started"
    )


def render_matrix_tab(data: dict):
    """Second dashboard tab: interview-date picker + Practice Matrix."""
    render_interview_date_picker()
    render_practice_matrix(data)


def main():
    """Main dashboard entry point."""
    data = get_dashboard_data()
    st.title("Google L6 Interview Prep")

    tab_cmd, tab_matrix = st.tabs(["Command Center", "Practice Matrix"])
    with tab_cmd:
        render_command_center(data)
    with tab_matrix:
        render_matrix_tab(data)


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
