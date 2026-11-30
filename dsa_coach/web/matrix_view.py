"""Pure HTML builders for the Practice Matrix grid.

No ``streamlit`` imports or I/O — cleanly separated from Streamlit rendering
so matrix markup can be tested directly and reused across UI surfaces.
"""

from __future__ import annotations

import html
from datetime import date

from dsa_coach.web.matrix_tooltips import (
    TOOLTIP_CSS,
    event_cell_tooltip_html,
    pattern_tooltip_html,
)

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

# Light-theme palette (historical default). The dark variant below mirrors every
# key so the HTML matrix stays readable on both light and dark surfaces.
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


def fmt_short_date(iso: str | None) -> str:
    """Format an ISO date as 'Mon DD', or an em dash when absent."""
    if not iso:
        return "—"
    try:
        return date.fromisoformat(iso).strftime("%b %d")
    except ValueError:
        return iso


def palette_for_theme(theme_type: str | None) -> dict[str, str]:
    """Return the colour palette matching the given theme ('dark' or light)."""
    return _PALETTE_DARK if theme_type == "dark" else _PALETTE_LIGHT


def _column_bg(d: str, today_key: str, pal: dict[str, str]) -> str:
    """Return the column background tint CSS fragment for a given day."""
    if d == today_key:
        return f"background:{pal['today_bg']};"
    if d > today_key:
        return f"background:{pal['future_bg']};"
    return ""


def _totals_cell_html(d: str, stats: dict, today_key: str, pal: dict[str, str]) -> str:
    """HTML for one day column in the totals row."""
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
    """Shared ``<colgroup>`` so the header and every pattern table align."""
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
    """Clickable ``<summary>`` bar: pattern name + done/total coverage badge."""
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
    pat_name = html.escape(str(pat["pattern_name"]))
    return (
        f'<summary style="background:{pal["pat_bg"]};padding:4px 8px;cursor:pointer;'
        f"font-weight:bold;font-size:0.84rem;border-bottom:1px solid {pal['border']};"
        'list-style-position:inside;user-select:none">'
        f"{trigger_open}{pat_name}{count_html}{tooltip}{trigger_close}"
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
    solved = fmt_short_date(prob.get("first_solved"))
    next_rev = fmt_short_date(prob.get("next_review_date"))
    next_rev_key = prob.get("next_review_date")
    lc_url = prob.get("leetcode_url", "")
    safe_name = html.escape(str(prob["name"]))
    if lc_url:
        safe_url = html.escape(lc_url, quote=True)
        name_html = (
            f'<a href="{safe_url}" target="_blank" rel="noopener noreferrer" '
            f'style="color:inherit;text-decoration:none;" '
            f"onmouseover=\"this.style.textDecoration='underline'\" "
            f"onmouseout=\"this.style.textDecoration='none'\">"
            f"{safe_name}</a>"
        )
    else:
        name_html = safe_name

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


def build_matrix_html(
    days: list[str],
    patterns: list[dict],
    *,
    today_key: str,
    pal: dict[str, str],
) -> str:
    """Assemble the complete Practice Matrix HTML (including tooltip CSS)."""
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

    td = f"padding:2px 4px;border-bottom:1px solid {pal['border']};vertical-align:middle;"
    th = (
        f"padding:3px 4px;border-bottom:2px solid {pal['border_strong']};"
        "text-align:center;font-size:0.76rem;white-space:nowrap;"
    )
    day_w = "width:32px;"
    date_w = "width:46px;"

    colgroup = _matrix_colgroup(days)
    table_open = (
        '<table style="border-collapse:collapse;width:100%;'
        'table-layout:fixed;font-family:inherit">'
    )

    header_ths = [
        f'<th style="{th}width:22px"></th>',
        f'<th style="{th}text-align:left">Problem</th>',
        f'<th style="{th}">Solved</th>',
        f'<th style="{th}">Due</th>',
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
        header_ths.append(f'<th style="{th}{day_w}{bg}">{label}</th>')
    header_row = "<tr>" + "".join(header_ths) + "</tr>"

    totals_tds = [
        f'<td style="{td}"></td>',
        f'<td style="{td}font-size:0.76rem;color:{pal["dim"]};font-style:italic">Daily totals</td>',
        f'<td style="{td}"></td>',
        f'<td style="{td}font-size:0.72rem;text-align:center;color:{pal["dim"]}">'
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

    pattern_blocks: list[str] = []
    for pat in patterns:
        rows = "".join(
            _problem_row_html(prob, days, today_key, pal, td, day_w, date_w)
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

    min_w = 314 + 32 * len(days)
    matrix_html = (
        '<div style="overflow-x:auto;margin-top:0.5rem">'
        f'<div style="min-width:{min_w}px">'
        + header_table
        + "".join(pattern_blocks)
        + "</div></div>"
    )
    return TOOLTIP_CSS + matrix_html
