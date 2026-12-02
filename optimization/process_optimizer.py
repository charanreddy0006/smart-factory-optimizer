"""Rule-based optimization recommendations and what-if scenario simulation.

IMPORTANT: scenario results are *simulated estimates* produced by re-running the
factory simulator with modified parameters. They are NOT measured industrial savings.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field, replace
from typing import Any

import numpy as np
import pandas as pd

from analytics.bottleneck_detector import (
    DRIVER_BOTH, DRIVER_CYCLE, DRIVER_DOWNTIME, BottleneckResult, detect_bottleneck)
from analytics.oee_calculator import line_oee
from analytics.production_metrics import line_summary, planned_time_s, station_summary
from config import (CAPACITY_IMBALANCE_RATIO, HIGH_DOWNTIME_PCT, HIGH_IDLE_PCT,
                    LOW_UTILIZATION_PCT, TICK_SECONDS)
from simulator.factory_simulator import run_headless
from simulator.machine_config import MachineConfig

SIMULATION_DISCLAIMER = (
    "Simulated improvement estimate - produced by re-running the factory simulator with modified "
    "parameters. These are NOT measured savings from a real factory.")


@dataclass
class Recommendation:
    """One rule-based recommendation. ``changes`` maps machine_id -> parameter changes."""

    priority: int                      # 1 = high, 2 = medium, 3 = low
    category: str
    station: str
    message: str
    expected_effect: str
    changes: dict[int, dict[str, Any]] = field(default_factory=dict)


def apply_changes(configs: list[MachineConfig], changes: dict[int, dict[str, Any]]) -> list[MachineConfig]:
    """Return new configs with ``changes`` applied (validated; originals untouched)."""
    by_id = {c.machine_id for c in configs}
    unknown = set(changes) - by_id
    if unknown:
        raise ValueError(f"Unknown machine id(s): {sorted(unknown)}")
    out = []
    for c in configs:
        params = dict(changes.get(c.machine_id, {}))
        if "buffer_capacity" in params:
            params["buffer_capacity"] = int(params["buffer_capacity"])
        out.append(replace(c, **params) if params else c)
    return out


def merge_changes(recs: list[Recommendation]) -> dict[int, dict[str, Any]]:
    """Combine the changes of several recommendations (higher priority wins on conflicts)."""
    merged: dict[int, dict[str, Any]] = {}
    for rec in sorted(recs, key=lambda r: -r.priority):
        for mid, params in rec.changes.items():
            merged.setdefault(mid, {}).update(params)
    return merged


def generate_recommendations(summary: pd.DataFrame, bottleneck: BottleneckResult,
                             configs: list[MachineConfig]) -> list[Recommendation]:
    """Apply the optimisation rules to measured KPIs. Returns recommendations sorted by priority."""
    recs: list[Recommendation] = []
    if summary.empty:
        return recs
    cfg = {c.machine_id: c for c in configs}
    bn_id = bottleneck.machine_id if bottleneck.detected else None

    if bn_id is not None and bn_id in cfg:
        c = cfg[bn_id]
        if bottleneck.primary_driver in (DRIVER_CYCLE, DRIVER_BOTH):
            new_ct = round(c.cycle_time_s * 0.90, 1)
            recs.append(Recommendation(
                1, "Improve bottleneck capacity", c.name,
                f"Improve the processing capacity of the bottleneck station {c.name}: cut its cycle time by 10% "
                f"({c.cycle_time_s:.0f}s -> {new_ct:.0f}s).",
                "Raises line throughput until the next station becomes the constraint.",
                {bn_id: {"cycle_time_s": new_ct}}))
        if bottleneck.primary_driver in (DRIVER_DOWNTIME, DRIVER_BOTH):
            new_mttr = round(max(0.5, c.mttr_min * 0.7), 1)
            recs.append(Recommendation(
                1, "Reduce downtime", c.name,
                f"Reduce downtime at bottleneck {c.name}: shorten repair time by 30% "
                f"({c.mttr_min:.0f} -> {new_mttr:.0f} min) with spares and standard repair procedures.",
                "Every recovered bottleneck hour is recovered line output.",
                {bn_id: {"mttr_min": new_mttr}}))

    for mid, row in summary.iterrows():
        if mid not in cfg:
            continue
        c = cfg[mid]
        if row["downtime_pct"] > HIGH_DOWNTIME_PCT and mid != bn_id:
            new_mttr = round(max(0.5, c.mttr_min * 0.7), 1)
            recs.append(Recommendation(
                2, "Reduce excessive downtime", c.name,
                f"{c.name} lost {row['downtime_pct']:.1f}% of planned time to downtime (limit {HIGH_DOWNTIME_PCT:.0f}%). "
                f"Reduce repair time by 30% ({c.mttr_min:.0f} -> {new_mttr:.0f} min).",
                "Lower downtime raises availability and OEE.", {mid: {"mttr_min": new_mttr}}))
        if row["breakdown_events"] >= 2 and c.pm_interval_min == 0:
            recs.append(Recommendation(
                2 if mid == bn_id else 3, "Schedule preventive maintenance", c.name,
                f"{c.name} had {int(row['breakdown_events'])} breakdowns and no preventive maintenance: schedule a 5-minute "
                f"service every 120 operating minutes.",
                "Planned short stops replace longer random breakdowns (modelled hazard reduction: 50%).",
                {mid: {"pm_interval_min": 120.0, "pm_duration_min": 5.0}}))
        idle_pct = row["starved_pct"] + row["blocked_pct"]
        if idle_pct > HIGH_IDLE_PCT and mid != bn_id:
            changes = {}
            if row["blocked_pct"] > row["starved_pct"] and mid + 1 in cfg:
                nxt = cfg[mid + 1]
                changes = {mid + 1: {"buffer_capacity": nxt.buffer_capacity + 10}}
                txt = (f"{c.name} is idle {idle_pct:.0f}% of the time, mostly blocked: enlarge the buffer in front of "
                       f"{nxt.name} by 10 units.")
            else:
                txt = (f"{c.name} is idle {idle_pct:.0f}% of the time (waiting for upstream input). Do not speed it up - "
                       f"relieve the upstream bottleneck or reassign its operators/tools to the constraint.")
            recs.append(Recommendation(3, "Reduce unnecessary idle time", c.name, txt,
                                       "Idle time falls only when flow between stations improves.", changes))
        if row["utilization_pct"] < LOW_UTILIZATION_PCT and mid != bn_id:
            recs.append(Recommendation(
                3, "Improve machine utilization", c.name,
                f"{c.name} utilisation is {row['utilization_pct']:.0f}% (below {LOW_UTILIZATION_PCT:.0f}%). Its capacity "
                f"exceeds what the line can feed it - re-balance work toward the constraint.",
                "Utilisation of non-bottleneck stations rises when the bottleneck is improved."))

    cap = summary["ideal_capacity_per_hr"]
    if len(cap) > 1 and cap.min() > 0 and cap.max() / cap.min() > CAPACITY_IMBALANCE_RATIO:
        fast = summary.loc[cap.idxmax(), "machine_name"]
        slow = summary.loc[cap.idxmin(), "machine_name"]
        recs.append(Recommendation(
            2, "Balance production capacity", f"{fast} / {slow}",
            f"Line is unbalanced: {fast} can make {cap.max():.0f} units/h but {slow} only {cap.min():.0f} units/h "
            f"({cap.max() / cap.min():.2f}x). Move resources from {fast} to {slow} instead of adding capacity everywhere.",
            "Balanced capacity reduces queues and idle time."))

    if not recs:
        recs.append(Recommendation(3, "Maintain", "Line", "No major loss detected. Keep monitoring KPIs.",
                                   "Stable operation."))
    return sorted(recs, key=lambda r: r.priority)


# --------------------------------------------------------------- scenarios
def _metrics(df: pd.DataFrame, tick_seconds: float) -> dict[str, Any]:
    S = station_summary(df, tick_seconds)
    planned = planned_time_s(df, tick_seconds)
    L = line_summary(S, planned)
    bn = detect_bottleneck(df, tick_seconds, S)
    return {
        "throughput_per_hr": L["throughput_per_hr"], "finished_goods": L["finished_goods"],
        "total_downtime_min": L["total_downtime_min"], "avg_utilization_pct": L["avg_utilization_pct"],
        "line_oee_pct": 100 * line_oee(S, L).oee, "defect_pct": L["defect_pct"],
        "bottleneck": bn.machine_name or "n/a",
        "station_utilization": dict(zip(S["machine_name"], S["utilization_pct"])),
    }


def run_scenario(configs: list[MachineConfig], ticks: int = 480, seed: int = 7,
                 tick_seconds: float = TICK_SECONDS, replications: int = 5) -> dict[str, Any]:
    """Simulate a configuration ``replications`` times (seeds seed..seed+n-1) and average the KPIs."""
    if not 10 <= ticks <= 20000:
        raise ValueError("ticks must be between 10 and 20000")
    if not 1 <= replications <= 50:
        raise ValueError("replications must be between 1 and 50")
    reps = [_metrics(run_headless(configs, ticks, seed + r, tick_seconds), tick_seconds)
            for r in range(replications)]
    num_keys = ["throughput_per_hr", "finished_goods", "total_downtime_min",
                "avg_utilization_pct", "line_oee_pct", "defect_pct"]
    out: dict[str, Any] = {k: float(np.mean([r[k] for r in reps])) for k in num_keys}
    names = [c.name for c in configs]
    out["station_utilization"] = {n: float(np.mean([r["station_utilization"][n] for r in reps])) for n in names}
    out["bottleneck"] = Counter(r["bottleneck"] for r in reps).most_common(1)[0][0]
    out["bottleneck_counts"] = dict(Counter(r["bottleneck"] for r in reps))
    out["replications"] = replications
    return out


@dataclass
class ComparisonResult:
    before: dict[str, Any]
    after: dict[str, Any]
    table: pd.DataFrame
    station_table: pd.DataFrame
    bottleneck_changed: bool
    disclaimer: str = SIMULATION_DISCLAIMER


def compare_scenarios(base_configs: list[MachineConfig], new_configs: list[MachineConfig],
                      ticks: int = 480, seed: int = 7, tick_seconds: float = TICK_SECONDS,
                      replications: int = 5) -> ComparisonResult:
    """Simulate baseline and modified configurations and build a before/after comparison."""
    before = run_scenario(base_configs, ticks, seed, tick_seconds, replications)
    after = run_scenario(new_configs, ticks, seed, tick_seconds, replications)
    rows = [
        ("Throughput (finished goods / h)", "throughput_per_hr"),
        ("Total production (finished goods)", "finished_goods"),
        ("Estimated downtime (min, all stations)", "total_downtime_min"),
        ("Average machine utilization (%)", "avg_utilization_pct"),
        ("Line OEE (%)", "line_oee_pct"),
        ("Defect rate (%)", "defect_pct"),
    ]
    table = pd.DataFrame([
        {"Metric": label, "Before": before[k], "After": after[k], "Change": after[k] - before[k],
         "Change %": (100 * (after[k] - before[k]) / before[k]) if before[k] else float("nan")}
        for label, k in rows])
    table.loc[len(table)] = ["Bottleneck station", before["bottleneck"], after["bottleneck"], "", ""]
    st = pd.DataFrame({"Station": list(before["station_utilization"]),
                       "Utilization before (%)": list(before["station_utilization"].values()),
                       "Utilization after (%)": [after["station_utilization"][n] for n in before["station_utilization"]]})
    return ComparisonResult(before, after, table, st, before["bottleneck"] != after["bottleneck"])
