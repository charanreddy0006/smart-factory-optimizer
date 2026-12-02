"""Page 7 - Production History (stored runs, details, records, export, maintenance)."""
from __future__ import annotations

import pandas as pd
import streamlit as st

from analytics.bottleneck_detector import detect_bottleneck
from analytics.oee_calculator import line_oee
from analytics.production_metrics import line_summary, planned_time_s, station_summary
from config import get_db_path
from dashboard.components import callout, empty_state, kpi_strip, table
from dashboard.state import AppContext
from database import db


@st.cache_data(show_spinner=False)
def _run_metrics(run_id: int, n_records: int, tick_seconds: float, db_file: str) -> dict:
    """KPIs of one stored run (cache key includes the record count, so live runs refresh)."""
    df = db.get_records(run_id)
    if df.empty:
        return {"good": 0, "throughput": 0.0, "oee": 0.0, "bottleneck": "n/a"}
    S = station_summary(df, tick_seconds)
    L = line_summary(S, planned_time_s(df, tick_seconds))
    bn = detect_bottleneck(df, tick_seconds, S)
    return {"good": L["finished_goods"], "throughput": L["throughput_per_hr"],
            "oee": 100 * line_oee(S, L).oee, "bottleneck": bn.machine_name or "n/a"}


def _select_run(runs: pd.DataFrame) -> None:
    rows = st.session_state.get("history_table", {}).get("selection", {}).get("rows", [])
    if rows:
        st.session_state.run_select = int(runs.iloc[rows[0]]["run_id"])


def render(ctx: AppContext) -> None:
    runs = db.list_runs()
    if runs.empty:
        st.info("The database contains no runs.")
    else:
        rows = []
        for r in runs.itertuples():
            m = _run_metrics(int(r.run_id), int(r.n_records), float(r.tick_seconds), str(get_db_path()))
            mins = int(r.n_ticks * r.tick_seconds / 60)
            rows.append({"Run": f"#{r.run_id}", "Type": r.source.title(), "Date": r.created_at[:16].replace("T", " "),
                         "Duration": f"{mins // 60}h {mins % 60:02d}m", "Good units": int(m["good"]),
                         "Throughput (/h)": round(m["throughput"], 1), "OEE (%)": round(m["oee"], 1),
                         "Bottleneck": m["bottleneck"]})
        st.subheader("Production runs")
        st.caption("Select a row to inspect that run.")
        selected = [int(i) for i, r in enumerate(runs["run_id"]) if int(r) == ctx.run_id]
        try:
            table(pd.DataFrame(rows), key="history_table", on_select=lambda: _select_run(runs),
                  selection_mode="single-row", column_config={"OEE (%)": st.column_config.NumberColumn(format="%.1f")})
        except TypeError:
            table(pd.DataFrame(rows))

    st.subheader(f"Run details" + (f" · #{ctx.run_id}" if ctx.run_id else ""))
    if ctx.df.empty:
        empty_state()
    else:
        L, bn = ctx.line, ctx.bottleneck
        kpi_strip([
            ("Good units", f"{L['finished_goods']:,.0f}", f"{L['scrapped_units']:.0f} scrapped"),
            ("Throughput", f"{L['throughput_per_hr']:.1f} /h", f"{L['elapsed_hr']:.1f} h simulated"),
            ("Line OEE", f"{100 * ctx.oee_line.oee:.1f}%", "in selected time range"),
            ("Bottleneck", bn.machine_name or "n/a", bn.primary_driver if bn.detected else bn.message),
        ])
        d = ctx.df[ctx.df["machine_id"].isin(ctx.machine_ids)]
        statuses = st.multiselect("Status", sorted(d["status"].unique()), default=sorted(d["status"].unique()))
        d = d[d["status"].isin(statuses)]
        view = d[["timestamp", "machine_name", "status", "production_count", "good_units", "defective_units",
                  "utilization", "downtime_s"]].copy()
        view["utilization"] = (view["utilization"] * 100).round(0)
        view.columns = ["Time", "Machine", "Status", "Units", "Good", "Defective", "Utilization %", "Downtime (s)"]
        st.caption(f"{len(view):,} records (simulated), filtered by the machines and time range above.")
        table(view, height=340)
        st.download_button("Download records (CSV)", d.drop(columns=["run_id"]).to_csv(index=False).encode("utf-8"),
                           file_name=f"run_{ctx.run_id}_records.csv", mime="text/csv")

    st.subheader("Database maintenance")
    if ctx.run_id is not None:
        with st.expander("Delete the selected run"):
            if st.checkbox(f"Yes, delete run #{ctx.run_id}", key="confirm_del_run"):
                if st.button("Delete run"):
                    db.delete_run(ctx.run_id)
                    st.session_state.pop("run_select", None)
                    st.rerun()
    with st.expander("Reset entire database"):
        callout("critical", "This permanently deletes ALL stored runs and records.")
        phrase = st.text_input("Type RESET to confirm", key="reset_phrase")
        if st.button("Reset database", disabled=phrase != "RESET"):
            db.reset_database()
            for k in ("run_select", "live_run_id", "sim", "reset_phrase"):
                st.session_state.pop(k, None)
            st.rerun()
