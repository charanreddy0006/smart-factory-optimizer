"""Overall Equipment Effectiveness (OEE = Availability x Performance x Quality).

Definitions used (documented in docs/methodology.md):

* Availability = operating time / planned time, operating = planned - downtime
  (breakdown + maintenance).
* Performance  = (ideal cycle time x units processed) / operating time, capped at 1.
  Idle time (starved / blocked) and slow cycles reduce Performance.
* Quality      = good units / total units processed.

Zero denominators return 0.0 instead of raising.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass

import numpy as np
import pandas as pd

from analytics.production_metrics import safe_div


@dataclass(frozen=True)
class OEEResult:
    availability: float
    performance: float
    quality: float
    oee: float

    def as_dict(self) -> dict[str, float]:
        return asdict(self)


def _vec_oee(planned, downtime, ideal_work, total, good):
    """Vectorised OEE core shared by every public function. Inputs are array-like."""
    planned, downtime, ideal_work, total, good = (
        np.asarray(x, dtype=float) for x in (planned, downtime, ideal_work, total, good))
    operating = np.clip(planned - downtime, 0.0, None)
    with np.errstate(divide="ignore", invalid="ignore"):
        a = np.where(planned > 0, operating / planned, 0.0)
        p = np.where(operating > 0, ideal_work / operating, 0.0)
        q = np.where(total > 0, good / total, 0.0)
    a, p, q = (np.clip(np.nan_to_num(x), 0.0, 1.0) for x in (a, p, q))
    return a, p, q, a * p * q


def compute_oee(planned_s: float, downtime_s: float, ideal_work_s: float,
                total_units: float, good_units: float) -> OEEResult:
    """OEE for one machine / period. ``ideal_work_s`` = sum(ideal cycle time x units)."""
    a, p, q, o = _vec_oee([planned_s], [downtime_s], [ideal_work_s], [total_units], [good_units])
    return OEEResult(float(a[0]), float(p[0]), float(q[0]), float(o[0]))


def station_oee(summary: pd.DataFrame) -> pd.DataFrame:
    """OEE components per station from :func:`station_summary` output."""
    cols = ["machine_name", "availability", "performance", "quality", "oee"]
    if summary.empty:
        return pd.DataFrame(columns=cols, index=pd.Index([], name="machine_id"))
    a, p, q, o = _vec_oee(summary["planned_s"], summary["downtime_s"], summary["ideal_work_s"],
                          summary["total_units"], summary["good_units"])
    return pd.DataFrame({"machine_name": summary["machine_name"], "availability": a,
                         "performance": p, "quality": q, "oee": o}, index=summary.index)


def line_oee(summary: pd.DataFrame, line: dict) -> OEEResult:
    """Line OEE: mean station availability x line performance x line quality.

    Line performance = exit rate / ideal line rate (slowest station's ideal capacity);
    line quality = finished goods / (finished goods + scrapped units).
    """
    if summary.empty:
        return OEEResult(0.0, 0.0, 0.0, 0.0)
    avail = float(station_oee(summary)["availability"].mean())
    perf = min(1.0, safe_div(line["exit_rate_per_hr"], line["ideal_line_rate_per_hr"]))
    qual = min(1.0, safe_div(line["finished_goods"], line["total_production"]))
    return OEEResult(avail, perf, qual, avail * perf * qual)


def oee_by_period(df: pd.DataFrame, tick_seconds: float, period_ticks: int = 60) -> pd.DataFrame:
    """OEE per machine per period (default 60 ticks), for trend charts."""
    cols = ["period", "timestamp", "machine_id", "machine_name",
            "availability", "performance", "quality", "oee"]
    if df.empty:
        return pd.DataFrame(columns=cols)
    d = df.copy()
    d["period"] = (d["tick"] - 1) // max(1, int(period_ticks))
    d["_iw"] = d["ideal_cycle_time"] * d["production_count"]
    g = d.groupby(["period", "machine_id", "machine_name"]).agg(
        n=("tick", "nunique"), down=("downtime_s", "sum"), iw=("_iw", "sum"),
        total=("production_count", "sum"), good=("good_units", "sum"), timestamp=("timestamp", "max"))
    a, p, q, o = _vec_oee(g["n"] * tick_seconds, g["down"], g["iw"], g["total"], g["good"])
    g["availability"], g["performance"], g["quality"], g["oee"] = a, p, q, o
    return g.reset_index()[cols]
