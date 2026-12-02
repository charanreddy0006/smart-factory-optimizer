"""Page 5 - OEE & Performance Analytics."""
from __future__ import annotations

import streamlit as st

from config import OEE_WORLD_CLASS
from dashboard.components import ACCENT, NEUTRAL_BAR, chart, empty_state, hbar, kpi_strip, table
from dashboard.state import AppContext


def _tone(v: float) -> str:
    return "normal" if v >= 0.85 else "warning" if v < 0.60 else "neutral"


def render(ctx: AppContext) -> None:
    if ctx.df.empty:
        empty_state()
        return
    o = ctx.oee_line
    kpi_strip([
        ("Availability", f"{100 * o.availability:.1f}%", "time not lost to downtime", _tone(o.availability)),
        ("Performance", f"{100 * o.performance:.1f}%", "actual speed vs ideal speed", _tone(o.performance)),
        ("Quality", f"{100 * o.quality:.1f}%", "good units / units produced", _tone(o.quality)),
        ("Overall OEE", f"{100 * o.oee:.1f}%", f"world-class benchmark {OEE_WORLD_CLASS:.0%}",
         "critical" if o.oee < 0.4 else _tone(o.oee)),
    ])

    with st.container(border=True):
        f, a, p, q = st.columns([2, 1.3, 1.3, 1.3], gap="large")
        f.markdown("**How OEE is calculated**")
        f.markdown("### OEE = A × P × Q  \nAvailability × Performance × Quality")
        a.markdown("**Availability**  \n(planned time - downtime) / planned time. Breakdowns and maintenance reduce it.")
        p.markdown("**Performance**  \nideal cycle time x units / operating time. Slow cycles and waiting for work reduce it.")
        q.markdown("**Quality**  \ngood units / units produced. Defective units reduce it.")

    so = ctx.oee_stations[ctx.oee_stations.index.isin(ctx.machine_ids)]
    names = list(so["machine_name"])
    chart(hbar(names, [dict(label="Availability", values=so["availability"] * 100, color=NEUTRAL_BAR),
                       dict(label="Performance", values=so["performance"] * 100, color="#93B4F5"),
                       dict(label="Quality", values=so["quality"] * 100, color="#5B8DEF"),
                       dict(label="OEE", values=so["oee"] * 100, color=ACCENT)], "%", height=420, fmt=".0f"),
          "OEE by station", "Stations that wait for the bottleneck lose OEE through Performance, not through their own faults.",
          key="oee_station")
    if len(so):
        worst = so["oee"].idxmin()
        comp = so.loc[worst, ["availability", "performance", "quality"]].astype(float).idxmin()
        st.caption(f"Lowest OEE: **{so.loc[worst, 'machine_name']}** ({100 * so.loc[worst, 'oee']:.1f}%), "
                   f"mainly limited by **{comp}** ({100 * so.loc[worst, comp]:.1f}%).")
    with st.expander("Station values"):
        t = so.copy()
        for c in ["availability", "performance", "quality", "oee"]:
            t[c] = (t[c] * 100).round(1)
        table(t.rename(columns={"machine_name": "Station", "availability": "Availability %", "performance": "Performance %",
                                "quality": "Quality %", "oee": "OEE %"}))
