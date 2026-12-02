"""Page 3 - Production Line Analysis."""
from __future__ import annotations

import streamlit as st

from analytics.bottleneck_detector import BottleneckResult
from dashboard.components import (ACCENT, NEUTRAL_BAR, CRIT, WARN, chart, empty_state, hbar, line_chart,
                                  table)
from dashboard.state import AppContext


def render(ctx: AppContext) -> None:
    if ctx.df.empty:
        empty_state()
        return
    S = ctx.summary[ctx.summary.index.isin(ctx.machine_ids)]
    cmp_ = ctx.bottleneck.comparison.reindex(S.index) if ctx.bottleneck.detected else None
    names = list(S["machine_name"])
    bn_name = ctx.bottleneck.machine_name if ctx.bottleneck.detected else None

    c1, c2 = st.columns(2, gap="large")
    with c1:
        chart(hbar(names, [dict(label="Good units / h", values=S["good_per_hr"], color=ACCENT)], "units/h", bn_name, height=330),
              "Station throughput", "Good units per hour. The bottleneck is highlighted.", key="pa_tp")
    with c2:
        series = [dict(label="Ideal capacity", values=S["ideal_capacity_per_hr"], color=NEUTRAL_BAR)]
        if cmp_ is not None:
            series.append(dict(label="Effective capacity", values=cmp_["effective_capacity_per_hr"], color="#93B4F5"))
        series.append(dict(label="Actual output", values=S["throughput_per_hr"], color=ACCENT))
        chart(hbar(names, series, "units/h", height=330, fmt=".0f"), "Ideal vs actual capacity",
              "Effective capacity = ideal capacity reduced by downtime and actual cycle time.", key="pa_cap")

    c3, c4 = st.columns(2, gap="large")
    with c3:
        down = S["downtime_s"] / S["ideal_cycle_s"]
        chart(hbar(names, [dict(label="Downtime", values=down, color=CRIT),
                           dict(label="Defects", values=S["defective_units"], color=WARN)],
                   "units", stacked=True, height=300, fmt=".0f"),
              "Production losses", "Units lost to downtime (at ideal speed) and defects. Waiting for work is not counted as a loss.",
              key="pa_loss")
    with c4:
        chart(hbar(names, [dict(label="Ideal cycle time", values=S["ideal_cycle_s"], color=NEUTRAL_BAR),
                           dict(label="Average actual cycle time", values=S["avg_cycle_time_s"], color=ACCENT)],
                   "seconds", height=300), "Processing time comparison",
              "The longest cycle time sets the maximum line speed.", key="pa_ct")

    q = ctx.df[ctx.df["machine_id"].isin(ctx.machine_ids)].copy()
    q["queue_smooth"] = q.groupby("machine_id")["queue_length"].transform(lambda s: s.rolling(10, min_periods=1).mean())
    chart(line_chart(q, "timestamp", "queue_smooth", "machine_name", "Queue (units)", unit="units"),
          "Queue build-up", "Input buffer in front of each station (10-minute average). A growing queue marks a station that cannot keep up.",
          key="pa_queue")

    with st.expander("Station details"):
        cols = {"machine_name": "Station", "total_units": "Units", "good_units": "Good", "defective_units": "Defective",
                "defect_pct": "Defect %", "utilization_pct": "Utilization %", "downtime_min": "Downtime (min)",
                "efficiency_pct": "Efficiency %", "avg_queue": "Avg queue", "breakdown_events": "Breakdowns"}
        table(S[list(cols)].rename(columns=cols).round(1))
        st.caption("Efficiency = good units / theoretical units at ideal cycle time over the planned time.")
