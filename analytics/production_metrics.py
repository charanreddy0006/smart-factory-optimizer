"""Production KPIs computed from simulator records (a Pandas DataFrame)."""
from __future__ import annotations

import numpy as np
import pandas as pd

from simulator.machine_config import STATUS_BREAKDOWN, STATUS_MAINTENANCE

SUMMARY_COLUMNS = [
    "machine_name", "total_units", "good_units", "defective_units", "defect_pct",
    "downtime_s", "downtime_min", "downtime_pct", "busy_s", "utilization_pct",
    "active_util_pct", "starved_s", "blocked_s", "starved_pct", "blocked_pct",
    "avg_cycle_time_s", "ideal_cycle_s", "ideal_capacity_per_hr", "ideal_work_s",
    "throughput_per_hr", "good_per_hr", "efficiency_pct", "avg_queue",
    "breakdown_events", "maintenance_events", "breakdown_downtime_s",
    "maintenance_downtime_s", "planned_s",
]


def safe_div(numerator: float, denominator: float, default: float = 0.0) -> float:
    """Divide safely: zero, None or NaN denominators return ``default``."""
    try:
        if denominator is None or denominator == 0 or pd.isna(denominator) or pd.isna(numerator):
            return default
        return float(numerator) / float(denominator)
    except (TypeError, ValueError):
        return default


def planned_time_s(df: pd.DataFrame, tick_seconds: float) -> float:
    """Planned production time = number of distinct ticks x tick length."""
    return float(df["tick"].nunique() * tick_seconds) if not df.empty else 0.0


def _event_starts(df: pd.DataFrame, status: str) -> pd.Series:
    """Number of separate episodes of ``status`` per machine."""
    d = df.sort_values(["machine_id", "tick"])
    is_s = d["status"] == status
    prev = is_s.groupby(d["machine_id"]).shift(1, fill_value=False).astype(bool)
    return (is_s & ~prev).groupby(d["machine_id"]).sum()


def station_summary(df: pd.DataFrame, tick_seconds: float) -> pd.DataFrame:
    """Per-station KPI table indexed by ``machine_id`` (empty frame for empty input).

    Percent columns are 0-100. ``*_pct`` idle shares are relative to planned time;
    ``active_util_pct`` is busy time relative to *operational* time (planned - downtime).
    """
    if df.empty:
        return pd.DataFrame(columns=SUMMARY_COLUMNS, index=pd.Index([], name="machine_id"))
    planned = planned_time_s(df, tick_seconds)
    d = df.copy()
    d["_cyc_w"] = d["cycle_time"].fillna(0.0) * d["production_count"]
    d["_ideal_work"] = d["ideal_cycle_time"] * d["production_count"]
    d["_bd_down"] = np.where(d["status"] == STATUS_BREAKDOWN, d["downtime_s"], 0.0)
    d["_pm_down"] = np.where(d["status"] == STATUS_MAINTENANCE, d["downtime_s"], 0.0)
    g = d.groupby("machine_id")
    s = pd.DataFrame({
        "machine_name": g["machine_name"].first(),
        "total_units": g["production_count"].sum(),
        "good_units": g["good_units"].sum(),
        "defective_units": g["defective_units"].sum(),
        "downtime_s": g["downtime_s"].sum(),
        "busy_s": g["busy_s"].sum(),
        "starved_s": g["starved_s"].sum(),
        "blocked_s": g["blocked_s"].sum(),
        "ideal_cycle_s": g["ideal_cycle_time"].mean(),
        "ideal_work_s": g["_ideal_work"].sum(),
        "avg_queue": g["queue_length"].mean(),
        "breakdown_downtime_s": g["_bd_down"].sum(),
        "maintenance_downtime_s": g["_pm_down"].sum(),
        "_cyc_w": g["_cyc_w"].sum(),
    })
    s["breakdown_events"] = _event_starts(d, STATUS_BREAKDOWN).reindex(s.index).fillna(0).astype(int)
    s["maintenance_events"] = _event_starts(d, STATUS_MAINTENANCE).reindex(s.index).fillna(0).astype(int)
    hours = planned / 3600.0
    operational = (planned - s["downtime_s"]).clip(lower=0)
    s["planned_s"] = planned
    s["defect_pct"] = [100 * safe_div(a, b) for a, b in zip(s["defective_units"], s["total_units"])]
    s["downtime_min"] = s["downtime_s"] / 60.0
    s["downtime_pct"] = [100 * safe_div(a, planned) for a in s["downtime_s"]]
    s["utilization_pct"] = [100 * safe_div(a, planned) for a in s["busy_s"]]
    s["active_util_pct"] = [100 * safe_div(a, b) for a, b in zip(s["busy_s"], operational)]
    s["starved_pct"] = [100 * safe_div(a, planned) for a in s["starved_s"]]
    s["blocked_pct"] = [100 * safe_div(a, planned) for a in s["blocked_s"]]
    s["avg_cycle_time_s"] = [
        safe_div(w, n, default=i) for w, n, i in zip(s["_cyc_w"], s["total_units"], s["ideal_cycle_s"])
    ]
    s["ideal_capacity_per_hr"] = [safe_div(3600.0, c) for c in s["ideal_cycle_s"]]
    s["throughput_per_hr"] = [safe_div(a, hours) for a in s["total_units"]]
    s["good_per_hr"] = [safe_div(a, hours) for a in s["good_units"]]
    s["efficiency_pct"] = [
        100 * safe_div(g_, safe_div(planned, c)) for g_, c in zip(s["good_units"], s["ideal_cycle_s"])
    ]
    return s.drop(columns="_cyc_w")[SUMMARY_COLUMNS].sort_index()


def line_summary(summary: pd.DataFrame, planned_s: float) -> dict:
    """Line-level KPIs (sequential flow: the last station defines finished goods).

    * ``units_entered``   - units completed at station 1 (entered the line)
    * ``finished_goods``  - good units completed at the last station (Good production)
    * ``scrapped_units``  - defective units from all stations (Defective production)
    * ``total_production``- finished goods + scrapped units (units that left the line)
    * ``wip_units``       - units still inside the line (buffers + in process)
    """
    keys = ["units_entered", "finished_goods", "scrapped_units", "total_production", "wip_units",
            "defect_pct", "throughput_per_hr", "exit_rate_per_hr", "total_downtime_min",
            "avg_utilization_pct", "ideal_line_rate_per_hr", "elapsed_hr"]
    if summary.empty:
        return {k: 0.0 for k in keys}
    ordered = summary.sort_index()
    entered = float(ordered["total_units"].iloc[0])
    finished = float(ordered["good_units"].iloc[-1])
    scrapped = float(ordered["defective_units"].sum())
    total = finished + scrapped
    hours = planned_s / 3600.0
    return {
        "units_entered": entered,
        "finished_goods": finished,
        "scrapped_units": scrapped,
        "total_production": total,
        "wip_units": max(0.0, entered - total),
        "defect_pct": 100 * safe_div(scrapped, total),
        "throughput_per_hr": safe_div(finished, hours),
        "exit_rate_per_hr": safe_div(total, hours),
        "total_downtime_min": float(ordered["downtime_min"].sum()),
        "avg_utilization_pct": float(ordered["utilization_pct"].mean()),
        "ideal_line_rate_per_hr": float(ordered["ideal_capacity_per_hr"].min()),
        "elapsed_hr": hours,
    }


def throughput_timeseries(df: pd.DataFrame, tick_seconds: float, bucket_ticks: int = 15) -> pd.DataFrame:
    """Units per hour per machine in buckets of ``bucket_ticks`` ticks."""
    cols = ["bucket", "timestamp", "machine_id", "machine_name", "units_per_hr"]
    if df.empty:
        return pd.DataFrame(columns=cols)
    d = df.copy()
    d["bucket"] = (d["tick"] - 1) // max(1, int(bucket_ticks))
    g = d.groupby(["bucket", "machine_id", "machine_name"]).agg(
        units=("production_count", "sum"), n=("tick", "nunique"), timestamp=("timestamp", "max"))
    g["units_per_hr"] = g["units"] / (g["n"] * tick_seconds / 3600.0)
    return g.reset_index()[cols]
