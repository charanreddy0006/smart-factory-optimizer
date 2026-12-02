"""Session state, sidebar filters and the shared per-run context object."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

import pandas as pd
import streamlit as st

from analytics.bottleneck_detector import BottleneckResult, detect_bottleneck
from analytics.oee_calculator import OEEResult, line_oee, station_oee
from analytics.production_metrics import line_summary, planned_time_s, station_summary
from config import DEMO_SEED, DEMO_TICKS, TICK_SECONDS
from database import db
from simulator.factory_simulator import FactorySimulator, run_headless
from simulator.machine_config import (MachineConfig, configs_from_json, configs_to_json, default_configs)


@dataclass
class AppContext:
    """Everything a page needs: selected run, filtered data and precomputed analytics."""

    run_id: int | None
    run: dict[str, Any] | None
    df_all: pd.DataFrame
    df: pd.DataFrame
    machine_ids: list[int]
    tick_seconds: float
    configs: list[MachineConfig]
    summary: pd.DataFrame = field(default_factory=pd.DataFrame)
    line: dict[str, float] = field(default_factory=dict)
    oee_line: OEEResult = OEEResult(0.0, 0.0, 0.0, 0.0)
    oee_stations: pd.DataFrame = field(default_factory=pd.DataFrame)
    bottleneck: BottleneckResult = field(default_factory=lambda: BottleneckResult(False, "No data"))


def ensure_demo_data() -> None:
    """On first start (empty database) store one simulated 8-hour demo run."""
    runs = db.list_runs()
    if runs.empty:
        cfgs = default_configs()
        start = datetime.now().replace(hour=6, minute=0, second=0, microsecond=0)
        df = run_headless(cfgs, DEMO_TICKS, DEMO_SEED, TICK_SECONDS, start)
        run_id = db.create_run(f"Demo run - simulated 8-hour shift (seed {DEMO_SEED})", "demo",
                               DEMO_SEED, TICK_SECONDS, start, configs_to_json(cfgs))
        recs = df.assign(timestamp=df["timestamp"].dt.strftime("%Y-%m-%dT%H:%M:%S")).to_dict("records")
        db.insert_records(run_id, recs)
        db.finish_run(run_id)


def get_simulator() -> FactorySimulator:
    if "sim" not in st.session_state:
        st.session_state.sim = FactorySimulator(default_configs())
    return st.session_state.sim


def reset_simulator() -> None:
    """Stop/close any live run and create a new simulator with the current machine settings."""
    sim = get_simulator()
    live = st.session_state.get("live_run_id")
    if live is not None:
        db.finish_run(live)
    st.session_state.live_run_id = None
    st.session_state.sim = FactorySimulator(list(sim.configs))


def build_context(show_filters: bool = False) -> AppContext:
    """Render the run selector (sidebar) and page filters (main area); assemble the context.

    Machine and time-range filters only affect tables/charts of pages that show them;
    the bottleneck analysis always uses the whole line within the selected time range.
    """
    runs = db.list_runs()
    run_ids = [int(r) for r in runs["run_id"]] if not runs.empty else []
    labels = {}
    for r in runs.itertuples():
        mins = int(r.n_ticks * r.tick_seconds / 60)
        dur = f"{mins // 60}h {mins % 60:02d}m" if mins >= 60 else f"{mins} min"
        labels[int(r.run_id)] = f"#{r.run_id}  {r.source.title()}  ({dur})"
    if "run_select" not in st.session_state or st.session_state.run_select not in run_ids:
        st.session_state.run_select = run_ids[0] if run_ids else None
    st.sidebar.markdown('<div style="height:8px"></div>', unsafe_allow_html=True)
    run_id = st.sidebar.selectbox("Production run", run_ids, key="run_select",
                                  format_func=lambda x: labels.get(x, str(x)),
                                  help="Every simulation is stored as a run in SQLite.")
    run = db.get_run(run_id) if run_id is not None else None
    df_all = db.get_records(run_id) if run_id is not None else pd.DataFrame()
    configs = configs_from_json(run["config_json"]) if run else default_configs()
    tick_seconds = float(run["tick_seconds"]) if run else float(TICK_SECONDS)
    names = {c.machine_id: c.name for c in configs}

    machine_ids = list(names)
    df = df_all
    if show_filters and not df_all.empty:
        t0, t1 = df_all["timestamp"].min().to_pydatetime(), df_all["timestamp"].max().to_pydatetime()
        c1, c2 = st.columns([3, 2])
        machine_ids = c1.multiselect("Machines", list(names), default=list(names), key=f"machines_{run_id}",
                                     format_func=lambda m: names[m], help="Filters tables and charts on this page.") or list(names)
        if t0 < t1:
            lo, hi = c2.slider("Simulated time range", min_value=t0, max_value=t1, value=(t0, t1), format="HH:mm",
                               key=f"time_{run_id}_{t1.isoformat()}")
            df = df_all[(df_all["timestamp"] >= lo) & (df_all["timestamp"] <= hi)]

    ctx = AppContext(run_id, run, df_all, df, machine_ids, tick_seconds, configs)
    if not df.empty:
        ctx.summary = station_summary(df, tick_seconds)
        ctx.line = line_summary(ctx.summary, planned_time_s(df, tick_seconds))
        ctx.oee_line = line_oee(ctx.summary, ctx.line)
        ctx.oee_stations = station_oee(ctx.summary)
        ctx.bottleneck = detect_bottleneck(df, tick_seconds, ctx.summary)
    return ctx
