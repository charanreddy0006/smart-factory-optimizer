"""Page 4 - Bottleneck Detection."""
from __future__ import annotations

import streamlit as st

from analytics.bottleneck_detector import WEIGHTS
from dashboard.components import (ACCENT, CRIT, NEUTRAL_BAR, bottleneck_severity, callout, chart, empty_state,
                                  hbar, kpi_strip, line_chart, recommendations, table)
from dashboard.state import AppContext
from optimization.process_optimizer import generate_recommendations


def render(ctx: AppContext) -> None:
    if ctx.df.empty:
        empty_state()
        return
    bn = ctx.bottleneck
    if not bn.detected:
        callout("info", "Bottleneck not available", bn.message)
        return
    cmp_ = bn.comparison
    nxt = cmp_.drop(bn.machine_id)["effective_capacity_per_hr"]
    next_name = cmp_.loc[nxt.idxmin(), "machine_name"] if len(nxt) else "n/a"

    callout(bottleneck_severity(bn), f"Bottleneck: {bn.machine_name}",
            f"{bn.primary_driver}  |  detection confidence {bn.confidence}")
    kpi_strip([
        ("Effective capacity", f"{bn.effective_capacity_per_hr:.1f} /h", f"{bn.machine_name}, after downtime"),
        ("Next most limiting", next_name, f"{bn.next_capacity_per_hr:.1f} units/h"),
        ("Capacity lost", f"{bn.headroom_units_per_hr:.1f} /h", f"up to ~{bn.headroom_units:.0f} units in this period",
         "critical" if bn.headroom_units_per_hr >= 5 else "warning"),
        ("Production lost to downtime", f"{bn.downtime_loss_units:.0f} units", f"at {bn.machine_name}"),
    ])

    c1, c2 = st.columns(2, gap="large")
    with c1:
        st.subheader("Why this station was identified")
        for reason in bn.reasons:
            st.markdown(f"- {reason}")
        if not bn.agrees_with_capacity_view:
            st.caption("The lowest-capacity station differs from the top-scoring one; queue and starvation evidence outweighed capacity.")
    with c2:
        st.subheader("What to improve")
        st.markdown(bn.recommended_action)
        recommendations([r for r in generate_recommendations(ctx.summary, bn, ctx.configs)
                         if r.station == bn.machine_name or r.priority == 1][:3])

    names = list(cmp_["machine_name"])
    c3, c4 = st.columns(2, gap="large")
    with c3:
        chart(hbar(names, [dict(label="Ideal capacity", values=cmp_["ideal_capacity_per_hr"], color=NEUTRAL_BAR),
                           dict(label="Effective capacity", values=cmp_["effective_capacity_per_hr"], color=ACCENT)],
                   "units/h", height=300, fmt=".0f"),
              "Station capacity comparison", "The station with the lowest effective capacity limits the whole line.", key="bn_cap")
    with c4:
        chart(hbar(names, [dict(label="Bottleneck score", values=cmp_["score"], color=ACCENT)], "score 0-1",
                   highlight=bn.machine_name, height=300, fmt=".2f"),
              "Detection score", "Weighted combination of capacity, load, queue, starvation and downtime.", key="bn_score")

    c5, c6 = st.columns(2, gap="large")
    with c5:
        q = ctx.df.copy()
        q["queue_smooth"] = q.groupby("machine_id")["queue_length"].transform(lambda s: s.rolling(10, min_periods=1).mean())
        chart(line_chart(q, "timestamp", "queue_smooth", "machine_name", "Queue (units)", unit="units", height=300),
              "Queue build-up", "Work piles up in front of the bottleneck.", key="bn_queue")
    with c6:
        S = ctx.summary
        chart(hbar(list(S["machine_name"]), [dict(label="Downtime (min)", values=S["downtime_min"], color=ACCENT)],
                   "minutes", highlight=bn.machine_name, height=300, fmt=".0f"),
              "Downtime by station", "Breakdown plus maintenance time in the selected period.", key="bn_down")

    with st.expander("How the detection works"):
        st.markdown(
            "The detector does **not** choose the machine with the lowest production count: in a serial line every "
            "station after the constraint is starved and produces less. Each station receives a score from 0 to 1:\n\n"
            + "\n".join(f"- **{k}** (weight {w:.2f})" for k, w in WEIGHTS.items()) +
            "\n\n- *constraint*: slowest effective capacity divided by this station's effective capacity "
            "(effective capacity = 3600 / average cycle time x availability)\n"
            "- *load*: busy share of operational time\n- *queue*: average input buffer length, normalised\n"
            "- *starvation*: share of time the **next** station waits for input\n- *downtime*: downtime share, normalised\n\n"
            "The score is multiplied by (1 - blocked share): a station that is often blocked is held back by something "
            "downstream. The highest score is the bottleneck. See `docs/methodology.md`.")
        t = cmp_.rename(columns={"machine_name": "Station", "ideal_capacity_per_hr": "Ideal /h", "effective_capacity_per_hr": "Effective /h",
                                 "availability_pct": "Availability %", "active_util_pct": "Busy %", "avg_queue": "Avg queue",
                                 "downstream_starved_pct": "Next starved %", "blocked_pct": "Blocked %",
                                 "downtime_pct": "Downtime %", "score": "Score", "rank": "Rank"}).reset_index(drop=True)
        table(t.round(2))
