"""Design system and reusable UI components.

One visual language for the whole application:
* colours: neutral surfaces, one accent (blue); green / amber / red only for status and severity
* severity levels: normal, warning, critical
* machine status: Running (green), Idle (grey), Maintenance (blue), Breakdown (red)
"""
from __future__ import annotations

import html
from typing import Any, Sequence

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from config import DATA_LABEL

# ------------------------------------------------------------------ palette
BG, SURFACE, TEXT, MUTED, ACCENT = "#F5F7FA", "#FFFFFF", "#172B4D", "#64748B", "#2563EB"
OK, WARN, CRIT, BORDER = "#16A34A", "#D97706", "#DC2626", "#E2E8F0"
NEUTRAL_BAR = "#CBD5E1"
FONT = '-apple-system, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif'

STATUS_COLORS = {"Running": OK, "Idle": "#94A3B8", "Maintenance": ACCENT, "Breakdown": CRIT}
SEVERITY_COLORS = {"normal": OK, "warning": WARN, "critical": CRIT, "neutral": TEXT}
NAV_GROUPS = {"Operations": 2, "Analysis": 3, "Improvement": 1, "Records": 1}  # items per group, in order

_CSS = f"""<style>
.stApp {{background:{BG}; color:{TEXT}; font-family:{FONT};}}
[data-testid="stHeader"] {{background:transparent;}}
[data-testid="stMainBlockContainer"] {{padding:.8rem 2.2rem 2rem; max-width:1280px;}}
[data-testid="stHeaderActionElements"] {{display:none;}}
[data-testid="stMainBlockContainer"] h2 {{font-size:1.55rem; font-weight:650; letter-spacing:-.01em; padding:0;}}
[data-testid="stMainBlockContainer"] h3 {{font-size:1.02rem; font-weight:600; padding:.9rem 0 .25rem;}}
.pdesc {{color:{MUTED}; font-size:.92rem; margin:-.2rem 0 .9rem;}}
section[data-testid="stSidebar"] {{background:{SURFACE}; border-right:1px solid {BORDER}; width:16.5rem !important; min-width:16.5rem !important;}}
section[data-testid="stSidebar"] [data-testid="stSidebarHeader"] {{display:none;}}
section[data-testid="stSidebar"] .block-container, [data-testid="stSidebarUserContent"] {{padding-top:1rem;}}
.brand {{display:flex; align-items:center; gap:10px; margin-bottom:2px;}}
.brand b {{font-size:1.02rem; color:{TEXT};}}
.bdesc {{color:{MUTED}; font-size:.78rem; margin:2px 0 14px; line-height:1.35;}}
[data-testid="stRadioGroup"] {{gap:0;}}
[data-testid="stRadioOption"] {{width:100%; padding:6px 10px; border-radius:6px; margin:0; cursor:pointer;}}
[data-testid="stRadioOption"]:hover {{background:{BG};}}
[data-testid="stRadioOption"][data-selected="true"] {{background:#EFF4FF; font-weight:600; color:{ACCENT};}}
[data-testid="stRadioOption"] > div > div:first-child {{display:none;}}
[data-testid="stRadioOption"] p {{font-size:.86rem; white-space:nowrap;}}
{{NAVCSS}}
div[data-testid="stVerticalBlockBorderWrapper"] {{background:{SURFACE}; border-color:{BORDER}; border-radius:10px;}}
.kpis {{display:flex; flex-wrap:wrap; background:{SURFACE}; border:1px solid {BORDER}; border-radius:10px; margin:.3rem 0 .6rem;}}
.kpi {{flex:1 1 190px; padding:13px 18px; border-right:1px solid {BORDER};}}
.kpi:last-child {{border-right:0;}}
.kpi .l {{font-size:.7rem; color:{MUTED}; text-transform:uppercase; letter-spacing:.06em; font-weight:600;}}
.kpi .v {{font-size:1.55rem; font-weight:650; line-height:1.3;}}
.kpi .s {{font-size:.76rem; color:{MUTED};}}
.flow {{display:flex; align-items:stretch; background:{SURFACE}; border:1px solid {BORDER}; border-radius:10px; padding:6px; margin:.2rem 0 .4rem;}}
.stn {{flex:1 1 0; min-width:0; padding:10px 14px; border-radius:8px; border:1px solid transparent;}}
.stn.bn {{border-color:{CRIT}; background:#FEF2F2;}}
.stn .n {{font-weight:600; font-size:.95rem;}}
.stn .t {{font-size:.8rem; color:{MUTED}; margin-top:2px;}}
.tag {{display:inline-block; font-size:.66rem; font-weight:700; color:{CRIT}; letter-spacing:.06em; margin-top:3px;}}
.sep {{align-self:center; color:#94A3B8; padding:0 2px; font-size:1.1rem;}}
.dot {{display:inline-block; width:9px; height:9px; border-radius:50%; margin-right:6px; vertical-align:baseline;}}
.rec {{display:flex; gap:10px; padding:7px 0; border-bottom:1px solid {BORDER}; font-size:.88rem; line-height:1.4;}}
.rec:last-child {{border-bottom:0;}}
.rec .dot {{margin-top:6px; flex:none;}}
.rec small {{color:{MUTED};}}
.stat {{font-size:.88rem; color:{MUTED}; margin:-.1rem 0 .5rem;}}
div[data-testid="stAlert"] {{border-radius:10px; font-size:.88rem;}}
div[data-testid="stAlert"] > div {{padding:.55rem .9rem;}}
</style>"""


def _nav_css() -> str:
    """Group headings above the navigation items (pure CSS, no extra widgets)."""
    rules, index = [], 1
    for name, count in NAV_GROUPS.items():
        rules.append(
            f'[data-testid="stRadioGroup"] > div:nth-child({index})::before'
            f'{{content:"{name.upper()}"; display:block; font-size:.64rem; letter-spacing:.09em; color:{MUTED};'
            f'font-weight:700; padding:{"0" if index == 1 else "12px"} 10px 4px;}}')
        index += count
    return "\n".join(rules)


def inject_css() -> None:
    st.markdown(_CSS.replace("{NAVCSS}", _nav_css()), unsafe_allow_html=True)


# ----------------------------------------------------------------- structure
def page_header(title: str, description: str) -> None:
    st.header(title)
    st.markdown(f'<div class="pdesc">{html.escape(description)}</div>', unsafe_allow_html=True)


def disclaimer() -> None:
    """Compact, always visible simulated-data notice."""
    st.info(DATA_LABEL.replace(" - all records", ": all records"), icon=":material/science:")


def dot(color: str) -> str:
    return f'<span class="dot" style="background:{color}"></span>'


def status_label(status: str) -> str:
    return f'{dot(STATUS_COLORS.get(status, MUTED))}{html.escape(status)}'


def kpi_strip(items: Sequence[tuple]) -> None:
    """One bordered strip of KPIs. Items: (label, value, caption, severity)."""
    cells = []
    for label, value, caption, *rest in items:
        color = SEVERITY_COLORS.get(rest[0] if rest else "neutral", TEXT)
        cells.append(f'<div class="kpi"><div class="l">{html.escape(label)}</div>'
                     f'<div class="v" style="color:{color}">{html.escape(str(value))}</div>'
                     f'<div class="s">{html.escape(caption)}</div></div>')
    st.markdown(f'<div class="kpis">{"".join(cells)}</div>', unsafe_allow_html=True)


def callout(severity: str, title: str, body: str = "") -> None:
    """Alert with severity: critical (red), warning (amber), normal (green), info."""
    text = f"**{title}**" + (f"  \n{body}" if body else "")
    icons = {"critical": ":material/error:", "warning": ":material/warning:",
             "normal": ":material/check_circle:", "info": ":material/info:"}
    fn = {"critical": st.error, "warning": st.warning, "normal": st.success}.get(severity, st.info)
    fn(text, icon=icons.get(severity, icons["info"]))


def bottleneck_severity(bn) -> str:
    """Severity of a bottleneck result: justified by the measured loss, not by decoration."""
    if not bn.detected:
        return "info"
    if bn.headroom_units_per_hr >= 5 or bn.downtime_loss_units >= 15:
        return "critical"
    return "warning" if bn.confidence != "low" else "normal"


def recommendations(recs: list, limit: int | None = None) -> None:
    """Compact recommendation list; the dot colour encodes priority."""
    colors = {1: CRIT, 2: WARN, 3: "#94A3B8"}
    rows = []
    for r in (recs[:limit] if limit else recs):
        rows.append(f'<div class="rec">{dot(colors.get(r.priority, MUTED))}<div><b>{html.escape(r.category)}'
                    f' &middot; {html.escape(r.station)}</b><br>{html.escape(r.message)}</div></div>')
    st.markdown("".join(rows), unsafe_allow_html=True)


def station_flow(snapshot: list[dict[str, Any]]) -> None:
    """Production line: station, status, utilization and bottleneck marker only."""
    parts = ['<div class="flow">']
    for i, s in enumerate(snapshot):
        tag = '<div class="tag">BOTTLENECK</div>' if s["bottleneck"] else ""
        parts.append(f'<div class="stn{" bn" if s["bottleneck"] else ""}">'
                     f'<div class="n">{html.escape(s["name"])}</div>'
                     f'<div class="t">{status_label(s["status"])}</div>'
                     f'<div class="t">Utilization {s["util"]:.0f}%</div>{tag}</div>')
        if i < len(snapshot) - 1:
            parts.append('<div class="sep">&#10095;</div>')
    parts.append("</div>")
    st.markdown("".join(parts), unsafe_allow_html=True)


def snapshot_from_df(df: pd.DataFrame, bottleneck_id: int | None = None, window: int = 10) -> list[dict[str, Any]]:
    """Latest state per machine; utilization averaged over the last ``window`` ticks."""
    if df.empty:
        return []
    last_tick = int(df["tick"].max())
    util = df[df["tick"] > last_tick - window].groupby("machine_id")["utilization"].mean()
    latest = df[df["tick"] == last_tick].sort_values("machine_id")
    return [{"id": int(r.machine_id), "name": r.machine_name, "status": r.status, "queue": int(r.queue_length),
             "util": float(util.get(r.machine_id, 0.0)) * 100, "bottleneck": r.machine_id == bottleneck_id}
            for r in latest.itertuples()]


def factory_status(snapshot: list[dict[str, Any]]) -> tuple[str, str]:
    """Return (label, severity)."""
    if not snapshot:
        return "No data", "neutral"
    down = [s for s in snapshot if s["status"] == "Breakdown"]
    maint = [s for s in snapshot if s["status"] == "Maintenance"]
    if len(down) >= 2:
        return f"{len(down)} machines broken down", "critical"
    if down:
        return f"{down[0]['name']} broken down", "warning"
    if maint:
        return f"{maint[0]['name']} in maintenance", "warning"
    return "Operational", "normal"


def status_line(label: str, severity: str, extra: str) -> None:
    st.markdown(f'<div class="stat">{dot(SEVERITY_COLORS.get(severity, MUTED))}<b style="color:{TEXT}">'
                f'{html.escape(label)}</b> &nbsp;|&nbsp; {html.escape(extra)}</div>', unsafe_allow_html=True)


# -------------------------------------------------------------------- charts
def style_fig(fig: go.Figure, height: int = 300, legend: bool = False) -> go.Figure:
    fig.update_layout(
        height=height, template=None, paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        font=dict(family=FONT, size=12, color=TEXT), margin=dict(l=4, r=12, t=30 if legend else 8, b=4), showlegend=legend,
        legend=dict(orientation="h", y=1.0, yanchor="bottom", x=0, font=dict(size=11), title=None),
        hoverlabel=dict(bgcolor="#fff", font_size=12), bargap=0.35)
    fig.update_xaxes(gridcolor=BORDER, zeroline=False, linecolor=BORDER, title_font=dict(size=11, color=MUTED))
    fig.update_yaxes(gridcolor=BORDER, zeroline=False, linecolor=BORDER, title_font=dict(size=11, color=MUTED))
    return fig


def hbar(names: Sequence[str], series: list[dict[str, Any]], unit: str, highlight: str | None = None,
         stacked: bool = False, height: int = 280, fmt: str = ".1f") -> go.Figure:
    """Horizontal bar chart for station comparison. series: dicts(label, values, color)."""
    fig = go.Figure()
    for s in series:
        colors = s.get("color", ACCENT)
        if highlight and len(series) == 1:
            colors = [CRIT if n == highlight else ACCENT for n in names]
        fig.add_bar(y=list(names), x=list(s["values"]), name=s["label"], orientation="h", marker_color=colors,
                    text=[format(v, fmt) if v >= (3 if stacked else 0) else "" for v in s["values"]], textposition="inside" if stacked else "outside",
                    cliponaxis=False, hovertemplate=f"%{{y}}<br>{s['label']}: %{{x:{fmt}}} {unit}<extra></extra>")
    fig.update_layout(barmode="stack" if stacked else "group")
    fig.update_yaxes(autorange="reversed", showgrid=False)
    fig.update_xaxes(title=unit)
    return style_fig(fig, height, legend=len(series) > 1)


def line_chart(df: pd.DataFrame, x: str, y: str, color: str | None, ytitle: str, xtitle: str = "Simulated time",
               height: int = 280, unit: str = "") -> go.Figure:
    palette = [ACCENT, "#0F766E", "#7C3AED", WARN, "#475569"]
    fig = go.Figure()
    groups = df.groupby(color) if color else [("", df)]
    for i, (name, g) in enumerate(groups):
        fig.add_scatter(x=g[x], y=g[y], mode="lines", name=str(name), line=dict(width=2, color=palette[i % len(palette)]),
                        hovertemplate=f"{name}<br>%{{x}}<br>%{{y:.1f}} {unit}<extra></extra>")
    fig.update_xaxes(title=xtitle, showgrid=False)
    fig.update_yaxes(title=ytitle, rangemode="tozero")
    return style_fig(fig, height, legend=bool(color))


def chart(fig: go.Figure, title: str, caption: str | None = None, key: str | None = None) -> None:
    """Chart inside a bordered surface with a title (the operational question it answers)."""
    with st.container(border=True):
        st.markdown(f"**{title}**")
        if caption:
            st.caption(caption)
        try:
            st.plotly_chart(fig, width="stretch", key=key, config={"displayModeBar": False})
        except TypeError:
            st.plotly_chart(fig, use_container_width=True, key=key, config={"displayModeBar": False})


def table(df: pd.DataFrame, **kwargs: Any) -> None:
    hide = kwargs.pop("hide_index", True)
    try:
        st.dataframe(df, width="stretch", hide_index=hide, **kwargs)
    except TypeError:
        st.dataframe(df, use_container_width=True, hide_index=hide, **kwargs)


def empty_state() -> None:
    st.info("No production records in the selected run or time range. Start the simulation on "
            "**Live Machine Monitoring** or choose another run in the sidebar.")
