"""Page 2 - Live Machine Monitoring (simulation controls + machine status table)."""
from __future__ import annotations

from datetime import datetime

import pandas as pd
import streamlit as st

from analytics.bottleneck_detector import detect_bottleneck
from analytics.production_metrics import station_summary, throughput_timeseries
from dashboard.components import (STATUS_COLORS, chart, factory_status, line_chart, snapshot_from_df,
                                  status_line, table)
from dashboard.state import AppContext, get_simulator, reset_simulator
from database import db
from simulator.factory_simulator import STATE_PAUSED, STATE_READY, STATE_RUNNING, STATE_STOPPED
from simulator.machine_config import PARAM_LIMITS, configs_to_json

WINDOW_TICKS = 60


# ------------------------------------------------------------------ callbacks
def _start() -> None:
    sim = get_simulator()
    if st.session_state.get("live_run_id") is None:
        run_id = db.create_run(f"Live simulation {datetime.now():%Y-%m-%d %H:%M:%S}", "live", sim.seed,
                               sim.tick_seconds, sim.start_time, configs_to_json(sim.configs))
        st.session_state.live_run_id = run_id
    st.session_state.run_select = st.session_state.live_run_id
    sim.start()


def _pause() -> None:
    get_simulator().pause()


def _resume() -> None:
    get_simulator().resume()


def _stop() -> None:
    get_simulator().stop()
    live = st.session_state.get("live_run_id")
    if live is not None:
        db.finish_run(live)


def _reset() -> None:
    reset_simulator()


def _status_style(value: str) -> str:
    name = value.replace("● ", "")
    return f"color:{STATUS_COLORS.get(name, '#64748B')}; font-weight:600"


# --------------------------------------------------------------------- panel
def _panel(run_id: int, live: bool, tick_seconds: float) -> None:
    """Live view. A Streamlit fragment: re-executes every 2 s while the simulation runs."""
    sim = get_simulator()
    if live and sim.state == STATE_RUNNING:
        recs = []
        for _ in range(int(st.session_state.get("ticks_per_refresh", 5))):
            recs.extend(sim.step())
        db.insert_records(run_id, recs)
    full = db.get_records(run_id)
    if full.empty:
        st.info("No data yet. Press **Start** to generate simulated production data.")
        return
    last = int(full["tick"].max())
    recent = full[full["tick"] > last - WINDOW_TICKS]
    bn = detect_bottleneck(full, tick_seconds)
    label, sev = factory_status(snapshot_from_df(recent, bn.machine_id if bn.detected else None))
    status_line(label, sev, f"simulated minute {last}" + ("  |  live" if live and sim.state == STATE_RUNNING else ""))

    S = station_summary(full, tick_seconds)
    status = recent[recent["tick"] == last].set_index("machine_id")["status"]
    tbl = pd.DataFrame({
        "Machine": S["machine_name"],
        "Status": [f"● {status.get(i, 'Idle')}" for i in S.index],
        "Production count": S["total_units"].astype(int),
        "Utilization": S["utilization_pct"].round(0),
        "Downtime (min)": S["downtime_min"].round(1),
        "Cycle time (s)": S["avg_cycle_time_s"].round(1),
    })
    tbl = tbl[tbl.index.isin(st.session_state.get("_mon_machine_ids", list(S.index)))]
    cfg = {"Utilization": st.column_config.ProgressColumn("Utilization", min_value=0, max_value=100, format="%.0f%%")}
    try:
        table(tbl.style.map(_status_style, subset=["Status"]).format(
            {"Production count": "{:,.0f}", "Downtime (min)": "{:.1f}", "Cycle time (s)": "{:.1f}"}), column_config=cfg)
    except Exception:  # Styler unavailable: plain table
        table(tbl, column_config=cfg)

    ts = throughput_timeseries(recent[recent["machine_id"].isin(tbl.index)], tick_seconds, bucket_ticks=5)
    if not ts.empty:
        fig = line_chart(ts, "timestamp", "units_per_hr", "machine_name", "Units per hour", unit="units/h", height=260)
        chart(fig, "Machine throughput, last hour", "Units processed per hour in 5-minute buckets", key=f"live_tp_{run_id}")


# ---------------------------------------------------------------------- page
def render(ctx: AppContext) -> None:
    sim = get_simulator()
    state = sim.state

    c = st.columns([1, 1, 1, 1, 1, 2])
    c[0].button("▶ Start", on_click=_start, disabled=state != STATE_READY, width="stretch")
    c[1].button("⏸ Pause", on_click=_pause, disabled=state != STATE_RUNNING, width="stretch")
    c[2].button("⏯ Resume", on_click=_resume, disabled=state != STATE_PAUSED, width="stretch")
    c[3].button("⏹ Stop", on_click=_stop, disabled=state not in (STATE_RUNNING, STATE_PAUSED), width="stretch")
    c[4].button("↺ Reset", on_click=_reset, width="stretch")
    c[5].selectbox("Speed", [1, 5, 15, 30], index=1, key="ticks_per_refresh", label_visibility="collapsed",
                   format_func=lambda n: f"Speed: {n} simulated min per refresh")
    st.caption(f"Simulator state: **{state}**  |  seed {sim.seed}")
    if state == STATE_STOPPED:
        st.warning("Simulation stopped. Press **Reset** to start a new run; the stored run stays in the database.")

    with st.expander("Machine parameters", expanded=False):
        st.caption("Applied immediately to the simulator and saved with the live run.")
        with st.form("machine_params"):
            new_values = {}
            for cfg in sim.configs:
                st.markdown(f"**{cfg.machine_id}. {cfg.name}**  ·  capacity {cfg.capacity_per_hour:.0f} units/h")
                cols = st.columns(5)
                new_values[cfg.machine_id] = {
                    "cycle_time_s": cols[0].number_input("Cycle time (s)", *PARAM_LIMITS["cycle_time_s"], value=float(cfg.cycle_time_s), key=f"p_ct_{cfg.machine_id}"),
                    "defect_rate": cols[1].number_input("Defect rate (%)", 0.0, 50.0, value=float(cfg.defect_rate * 100), key=f"p_df_{cfg.machine_id}") / 100.0,
                    "mtbf_min": cols[2].number_input("MTBF (min)", *PARAM_LIMITS["mtbf_min"], value=float(cfg.mtbf_min), key=f"p_mb_{cfg.machine_id}"),
                    "mttr_min": cols[3].number_input("MTTR (min)", *PARAM_LIMITS["mttr_min"], value=float(cfg.mttr_min), key=f"p_mr_{cfg.machine_id}"),
                    "pm_interval_min": cols[4].number_input("PM interval (min, 0=off)", 0.0, 100000.0, value=float(cfg.pm_interval_min), key=f"p_pm_{cfg.machine_id}"),
                }
            if st.form_submit_button("Apply parameters"):
                try:
                    for mid, params in new_values.items():
                        sim.configure(mid, **params)
                    live = st.session_state.get("live_run_id")
                    if live is not None:
                        db.update_run_config(live, configs_to_json(sim.configs))
                    st.success("Parameters updated.")
                except ValueError as exc:
                    st.error(f"Invalid parameter: {exc}")

    st.session_state["_mon_machine_ids"] = ctx.machine_ids
    live_id = st.session_state.get("live_run_id")
    run_id = live_id if live_id is not None and state in (STATE_RUNNING, STATE_PAUSED) else ctx.run_id
    if run_id is None:
        st.info("No data yet. Press **Start**.")
        return
    is_live = run_id == live_id
    if not is_live:
        st.caption(f"Showing stored run #{run_id} (not live). Press Start to generate a new run.")
    running = is_live and sim.state == STATE_RUNNING
    panel = st.fragment(run_every=2 if running else None)(_panel)
    panel(run_id, is_live, float(sim.tick_seconds if is_live else ctx.tick_seconds))
