"""Page 1 - Factory Overview."""
from __future__ import annotations

import streamlit as st

from analytics.production_metrics import throughput_timeseries
from dashboard.components import (bottleneck_severity, callout, chart, empty_state, factory_status,
                                  kpi_strip, line_chart, recommendations, snapshot_from_df, station_flow, status_line)
from dashboard.state import AppContext
from optimization.process_optimizer import generate_recommendations


def render(ctx: AppContext) -> None:
    if ctx.df.empty:
        empty_state()
        return
    bn, L = ctx.bottleneck, ctx.line
    sev = bottleneck_severity(bn)
    snap = snapshot_from_df(ctx.df, bn.machine_id if bn.detected else None)
    label, status_sev = factory_status(snap)
    status_line(label, status_sev, f"{ctx.run['label']}  |  {ctx.df['tick'].nunique()} simulated minutes")

    oee = 100 * ctx.oee_line.oee
    kpi_strip([
        ("Total good production", f"{L['finished_goods']:,.0f}", f"units  |  {L['scrapped_units']:.0f} scrapped"),
        ("Production throughput", f"{L['throughput_per_hr']:.1f} /h", f"ideal line rate {L['ideal_line_rate_per_hr']:.0f} /h"),
        ("Overall line OEE", f"{oee:.1f}%", "availability x performance x quality",
         "normal" if oee >= 85 else "critical" if oee < 40 else "warning" if oee < 60 else "neutral"),
        ("Current bottleneck", bn.machine_name if bn.detected else "n/a",
         bn.primary_driver if bn.detected else bn.message, sev if sev in ("critical", "warning") else "neutral"),
    ])

    st.subheader("Production line")
    station_flow(snap)

    left, right = st.columns([3, 2], gap="large")
    with left:
        last_id = int(ctx.df["machine_id"].max())
        ts = throughput_timeseries(ctx.df[ctx.df["machine_id"] == last_id], ctx.tick_seconds, 30)
        fig = line_chart(ts, "timestamp", "units_per_hr", None, "Units per hour", unit="units/h", height=215)
        fig.add_hline(y=L["ideal_line_rate_per_hr"], line_dash="dot", line_color="#94A3B8",
                      annotation_text="ideal line rate", annotation_font_color="#64748B")
        chart(fig, "Line output over time (units/h, 30-minute buckets)", key="ov_trend")
    with right:
        if bn.detected:
            callout(sev, f"Bottleneck: {bn.machine_name}", f"{bn.reasons[0]}")
            st.caption(f"Capacity limited by {bn.machine_name}; fixing it could add up to "
                       f"{bn.headroom_units_per_hr:.0f} units/h.")
        else:
            callout("info", "Bottleneck not available", bn.message)
        st.subheader("Priority recommendations")
        recommendations(generate_recommendations(ctx.summary, bn, ctx.configs), limit=3)
