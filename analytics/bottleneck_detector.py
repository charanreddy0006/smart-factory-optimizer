"""Bottleneck detection for a sequential production line.

The detector does NOT pick the station with the lowest production count: in a
serial line every downstream station is starved by the constraint, so the
*last* stations usually have the lowest counts while being perfectly healthy.
Instead a weighted score combines five signals (details: docs/methodology.md):

    constraint  (0.35)  min effective capacity / station effective capacity
    load        (0.20)  busy share of operational time
    queue       (0.20)  average input-buffer length (normalised to the max)
    starvation  (0.15)  share of time the NEXT station waits for input
    downtime    (0.10)  downtime share (normalised to the max)

The score is multiplied by (1 - blocked share): a station that is often blocked
is being held back by something downstream and is therefore not the constraint.
Effective capacity = (3600 / average actual cycle time) x availability.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from analytics.production_metrics import planned_time_s, safe_div, station_summary
from config import HIGH_DOWNTIME_PCT

WEIGHTS = {"constraint": 0.35, "load": 0.20, "queue": 0.20, "starvation": 0.15, "downtime": 0.10}
MIN_TICKS = 10

DRIVER_CYCLE = "Process speed (longest cycle time)"
DRIVER_DOWNTIME = "Downtime / availability losses"
DRIVER_BOTH = "Slow process speed combined with downtime"
DRIVER_VARIABILITY = "Cycle-time variability and short stops"


@dataclass
class BottleneckResult:
    detected: bool
    message: str = ""
    machine_id: int | None = None
    machine_name: str | None = None
    score: float = 0.0
    confidence: str = "n/a"
    primary_driver: str = ""
    reasons: list[str] = field(default_factory=list)
    recommended_action: str = ""
    effective_capacity_per_hr: float = 0.0
    next_capacity_per_hr: float = 0.0
    headroom_units_per_hr: float = 0.0
    headroom_units: float = 0.0
    downtime_loss_units: float = 0.0
    capacity_constraint_id: int | None = None
    agrees_with_capacity_view: bool = True
    comparison: pd.DataFrame = field(default_factory=pd.DataFrame)


def _norm_by_max(s: pd.Series) -> pd.Series:
    m = float(s.max()) if len(s) else 0.0
    return s / m if m > 0 else s * 0.0


def detect_bottleneck(df: pd.DataFrame, tick_seconds: float,
                      summary: pd.DataFrame | None = None) -> BottleneckResult:
    """Identify the station that limits line throughput (see module docstring)."""
    if df is None or df.empty or df["tick"].nunique() < MIN_TICKS:
        return BottleneckResult(False, f"Insufficient data: at least {MIN_TICKS} simulation ticks are required.")
    S = summary if summary is not None else station_summary(df, tick_seconds)
    if S.empty or S["total_units"].sum() == 0:
        return BottleneckResult(False, "No units have been processed yet.")
    planned = planned_time_s(df, tick_seconds)
    hours = planned / 3600.0

    cycle = S["avg_cycle_time_s"].where(S["avg_cycle_time_s"] > 0, S["ideal_cycle_s"])
    avail = (1.0 - S["downtime_s"] / planned).clip(0, 1)
    eff_cap = (3600.0 / cycle) * avail
    min_cap = float(eff_cap.min())
    constraint = pd.Series(np.where(eff_cap > 0, min_cap / eff_cap.where(eff_cap > 0, 1.0), 1.0), index=S.index)
    load = (S["active_util_pct"] / 100.0).clip(0, 1)
    queue = _norm_by_max(S["avg_queue"])
    starvation = (S["starved_pct"].shift(-1).fillna(0.0) / 100.0).clip(0, 1)  # next station starved
    downtime = _norm_by_max(S["downtime_pct"])
    operational = (planned - S["downtime_s"]).clip(lower=1.0)
    blocked_frac = (S["blocked_s"] / operational).clip(0, 1)

    score = (WEIGHTS["constraint"] * constraint + WEIGHTS["load"] * load + WEIGHTS["queue"] * queue
             + WEIGHTS["starvation"] * starvation + WEIGHTS["downtime"] * downtime) * (1.0 - blocked_frac)

    comparison = pd.DataFrame({
        "machine_name": S["machine_name"],
        "ideal_capacity_per_hr": S["ideal_capacity_per_hr"],
        "effective_capacity_per_hr": eff_cap,
        "availability_pct": avail * 100.0,
        "active_util_pct": S["active_util_pct"],
        "avg_queue": S["avg_queue"],
        "downstream_starved_pct": starvation * 100.0,
        "blocked_pct": S["blocked_pct"],
        "downtime_pct": S["downtime_pct"],
        "score": score,
    })
    comparison["rank"] = comparison["score"].rank(ascending=False, method="first").astype(int)

    bn_id = int(score.idxmax())
    row = S.loc[bn_id]
    ordered_scores = score.sort_values(ascending=False)
    gap = float(ordered_scores.iloc[0] - ordered_scores.iloc[1]) if len(ordered_scores) > 1 else 1.0
    confidence = "high" if gap > 0.10 else "medium" if gap > 0.03 else "low"

    cap_id = int(eff_cap.idxmin())
    nominal_id = int(S["ideal_capacity_per_hr"].idxmin())
    high_dt = float(row["downtime_pct"]) >= HIGH_DOWNTIME_PCT / 2.0
    if bn_id == nominal_id and high_dt:
        driver = DRIVER_BOTH
    elif bn_id == nominal_id:
        driver = DRIVER_CYCLE
    elif high_dt:
        driver = DRIVER_DOWNTIME
    else:
        driver = DRIVER_VARIABILITY

    others = eff_cap.drop(bn_id)
    next_cap = float(others.min()) if len(others) else float(eff_cap[bn_id])
    bn_cap = float(eff_cap[bn_id])
    headroom = max(0.0, next_cap - bn_cap)
    down_loss = safe_div(float(row["downtime_s"]), float(cycle[bn_id]))

    reasons = [f"Effective capacity {bn_cap:.1f} units/h (ideal {row['ideal_capacity_per_hr']:.1f}); "
               f"next most limiting station: {next_cap:.1f} units/h."]
    if bn_id == nominal_id:
        reasons.append(f"Longest ideal cycle time in the line ({row['ideal_cycle_s']:.0f} s).")
    if high_dt or bn_id != nominal_id:
        reasons.append(f"Downtime {row['downtime_min']:.0f} min ({row['downtime_pct']:.1f}% of planned time, "
                       f"{int(row['breakdown_events'])} breakdowns).")
    if float(row["avg_queue"]) >= 1.0:
        reasons.append(f"Work piles up in front of it: average input queue {row['avg_queue']:.1f} units.")
    nxt_starved = float(starvation[bn_id]) * 100
    if bn_id != S.index.max() and nxt_starved >= 5:
        nxt_name = S["machine_name"].shift(-1)[bn_id]
        reasons.append(f"Downstream station {nxt_name} waits for input {nxt_starved:.0f}% of the time.")
    if float(row["active_util_pct"]) >= 85:
        reasons.append(f"Busy {row['active_util_pct']:.0f}% of its operational time.")

    if driver in (DRIVER_CYCLE, DRIVER_BOTH):
        action = (f"Increase the processing speed of {row['machine_name']} (tooling, fixtures, parallel station or "
                  f"better method). Every second saved per unit adds ~{3600 / max(cycle[bn_id] - 1, 1) - 3600 / cycle[bn_id]:.1f} "
                  f"units/h until the next constraint ({next_cap:.1f} units/h) is reached.")
        if driver == DRIVER_BOTH:
            action += " Also cut its downtime (preventive maintenance, spare parts, faster repair)."
    elif driver == DRIVER_DOWNTIME:
        action = (f"Reduce downtime at {row['machine_name']}: schedule preventive maintenance, stock critical spares "
                  f"and shorten repair time. Recovering its downtime would add up to ~{down_loss:.0f} units.")
    else:
        action = (f"Stabilise {row['machine_name']}: reduce cycle-time variation and short stops, and add buffer "
                  f"capacity so it never waits for work.")

    return BottleneckResult(
        detected=True, message="Bottleneck identified.", machine_id=bn_id,
        machine_name=str(row["machine_name"]), score=float(score[bn_id]), confidence=confidence,
        primary_driver=driver, reasons=reasons, recommended_action=action,
        effective_capacity_per_hr=bn_cap, next_capacity_per_hr=next_cap,
        headroom_units_per_hr=headroom, headroom_units=headroom * hours,
        downtime_loss_units=down_loss, capacity_constraint_id=cap_id,
        agrees_with_capacity_view=(cap_id == bn_id), comparison=comparison,
    )
