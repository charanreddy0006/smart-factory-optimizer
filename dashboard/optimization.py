"""Page 6 - Process Optimization Simulator (what-if analysis on a copy of the line)."""
from __future__ import annotations

import streamlit as st

from dashboard.components import ACCENT, NEUTRAL_BAR, callout, chart, empty_state, hbar, recommendations, table
from dashboard.state import AppContext
from optimization.process_optimizer import (SIMULATION_DISCLAIMER, apply_changes, compare_scenarios,
                                            generate_recommendations, merge_changes)
from simulator.machine_config import PARAM_LIMITS

FIELDS = [("cycle_time_s", "Cycle time (s)"), ("mtbf_min", "MTBF (min)"), ("mttr_min", "Repair time MTTR (min)"),
          ("pm_interval_min", "Preventive maintenance every (min, 0 = off)"),
          ("pm_duration_min", "Maintenance duration (min)"), ("buffer_capacity", "Input buffer (units)")]


def _store(rid: int) -> dict:
    return st.session_state.setdefault(f"scn_{rid}", {})


def _ver(rid: int) -> int:
    return st.session_state.setdefault(f"scnver_{rid}", 0)


def _commit(rid: int, ver: int, mid: int, field: str) -> None:
    _store(rid).setdefault(mid, {})[field] = st.session_state[f"w_{rid}_{ver}_{mid}_{field}"]


def _load(rid: int, changes: dict) -> None:
    """Replace the scenario by ``changes``. Bumping the version gives the inputs new keys, so they re-read it."""
    st.session_state[f"scn_{rid}"] = {m: dict(p) for m, p in changes.items()}
    st.session_state[f"scnver_{rid}"] = _ver(rid) + 1


def render(ctx: AppContext) -> None:
    if ctx.df.empty or ctx.run_id is None:
        empty_state()
        return
    rid, base = ctx.run_id, ctx.configs
    by_id = {c.machine_id: c for c in base}
    scenario = _store(rid)
    recs = generate_recommendations(ctx.summary, ctx.bottleneck, base)

    left, right = st.columns([3, 2], gap="large")
    with left:
        st.subheader("1. Choose a machine and change it")
        default = ctx.bottleneck.machine_id if ctx.bottleneck.detected else base[0].machine_id
        mid = st.selectbox("Machine", list(by_id), index=list(by_id).index(default), key=f"sel_{rid}",
                           format_func=lambda m: f"{by_id[m].name}" + ("  (bottleneck)" if m == default and ctx.bottleneck.detected else ""))
        cfg = by_id[mid]
        cols = st.columns(2)
        for i, (f, label) in enumerate(FIELDS):
            lo, hi = PARAM_LIMITS[f]
            current = scenario.get(mid, {}).get(f, getattr(cfg, f))
            cols[i % 2].number_input(label, float(lo), float(hi), value=float(current), key=f"w_{rid}_{_ver(rid)}_{mid}_{f}",
                                     on_change=_commit, args=(rid, _ver(rid), mid, f),
                                     help=f"Baseline: {getattr(cfg, f):g}")
        changed = [f"{by_id[m].name}: " + ", ".join(f"{dict(FIELDS)[k].split(' (')[0]} {getattr(by_id[m], k):g} → {v:g}"
                                                      for k, v in p.items() if getattr(by_id[m], k) != v)
                   for m, p in scenario.items() if any(getattr(by_id[m], k) != v for k, v in p.items())]
        st.caption("Scenario changes: " + ("; ".join(changed) if changed else "none yet (baseline)"))
    with right:
        st.subheader("Suggested changes")
        recommendations(recs, limit=3)
        st.button("Load recommended changes", on_click=_load, args=(rid, merge_changes(recs)), width="stretch")
        st.button("Reset scenario to baseline", on_click=_load, args=(rid, {}), width="stretch")

    with st.expander("Simulation settings"):
        s1, s2, s3 = st.columns(3)
        ticks = s1.number_input("Simulated minutes per run", 60, 5000, 480, step=60)
        reps = s2.number_input("Replications (averaged)", 1, 20, 5)
        seed = s3.number_input("Random seed", 0, 99999, 7)

    st.subheader("2. Simulate")
    if st.button("Run before / after simulation", type="primary"):
        try:
            new_cfgs = apply_changes(base, {m: dict(p) for m, p in scenario.items()})
            with st.spinner("Simulating baseline and modified line..."):
                st.session_state[f"opt_result_{rid}"] = compare_scenarios(base, new_cfgs, int(ticks), int(seed),
                                                                         ctx.tick_seconds, int(reps))
        except ValueError as exc:
            st.error(f"Invalid scenario parameters: {exc}")
    st.caption("The stored production run is never modified; scenarios run on a copy of the machine configuration.")

    res = st.session_state.get(f"opt_result_{rid}")
    if res is None:
        st.info("Change a machine (or load the suggested changes), then run the simulation.")
        return
    st.subheader("Before vs after (simulated estimate)")
    callout("warning", "Simulated estimate", SIMULATION_DISCLAIMER)
    b, a = res.before, res.after
    rows = [("Production throughput (units/h)", b["throughput_per_hr"], a["throughput_per_hr"], ".1f"),
            ("Total good production (units)", b["finished_goods"], a["finished_goods"], ".0f"),
            ("Estimated downtime (min)", b["total_downtime_min"], a["total_downtime_min"], ".0f"),
            ("Line OEE (%)", b["line_oee_pct"], a["line_oee_pct"], ".1f")]
    import pandas as pd
    t = pd.DataFrame([{"Metric": n, "Before": format(x, f), "After": format(y, f), "Change": format(y - x, "+" + f)}
                      for n, x, y, f in rows])
    t.loc[len(t)] = ["Bottleneck station", b["bottleneck"], a["bottleneck"],
                     "changed" if res.bottleneck_changed else "unchanged"]
    c1, c2 = st.columns([5, 4], gap="large")
    with c1:
        table(t)
    with c2:
        st_ = res.station_table
        chart(hbar(list(st_["Station"]), [dict(label="Before", values=st_["Utilization before (%)"], color=NEUTRAL_BAR),
                                          dict(label="After", values=st_["Utilization after (%)"], color=ACCENT)],
                   "utilization %", height=280, fmt=".0f"), "Machine utilization, before vs after", key="opt_util")
    st.caption(f"Averaged over {b['replications']} replications. Bottleneck votes before: {b['bottleneck_counts']}, "
               f"after: {a['bottleneck_counts']}.")
