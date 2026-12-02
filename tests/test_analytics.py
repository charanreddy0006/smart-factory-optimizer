import math

import pandas as pd
import pytest

from analytics.production_metrics import (line_summary, planned_time_s, safe_div, station_summary,
                                          throughput_timeseries)
from simulator.factory_simulator import run_headless
from tests.helpers import START, det_configs


def make_df(ticks=60):
    """Hand-made records for two stations so every KPI can be checked by hand."""
    rows = []
    for t in range(1, ticks + 1):
        down = 60.0 if t <= 6 else 0.0           # station 2: 6 minutes breakdown
        for mid, name, cnt, good in [(1, "A", 2, 2), (2, "B", 0 if down else 1, 0 if down else 1)]:
            bad = 1 if (mid == 1 and t % 10 == 0) else 0
            rows.append(dict(tick=t, timestamp=START, machine_id=mid, machine_name=name,
                             production_count=cnt, good_units=good - bad if mid == 1 else good, defective_units=bad,
                             cycle_time=30.0 if cnt else None, ideal_cycle_time=30.0 if mid == 1 else 60.0,
                             downtime_s=down if mid == 2 else 0.0,
                             status="Breakdown" if (mid == 2 and down) else "Running",
                             utilization=1.0 if cnt else 0.0, busy_s=60.0 if cnt else 0.0, starved_s=0.0,
                             blocked_s=0.0, queue_length=3))
    return pd.DataFrame(rows)


def test_safe_div():
    assert safe_div(1, 0) == 0.0 and safe_div(1, None) == 0.0 and safe_div(1, float("nan")) == 0.0
    assert safe_div(6, 3) == 2.0 and safe_div(1, 0, default=-1) == -1


def test_station_summary_hand_checked():
    df = make_df()
    S = station_summary(df, 60.0)
    a, b = S.loc[1], S.loc[2]
    assert a["total_units"] == 120 and a["defective_units"] == 6 and a["good_units"] == 114
    assert a["defect_pct"] == pytest.approx(5.0)
    assert b["total_units"] == 54 and b["downtime_min"] == pytest.approx(6.0)
    assert b["downtime_pct"] == pytest.approx(10.0)
    assert b["breakdown_events"] == 1 and b["breakdown_downtime_s"] == 360
    assert a["throughput_per_hr"] == pytest.approx(120.0)           # 120 units in 1 hour
    assert a["avg_cycle_time_s"] == pytest.approx(30.0)
    assert a["utilization_pct"] == pytest.approx(100.0)
    assert b["utilization_pct"] == pytest.approx(90.0)
    assert b["active_util_pct"] == pytest.approx(100.0)              # busy 100% of operational time
    assert a["efficiency_pct"] == pytest.approx(100 * 114 / (3600 / 30))
    assert a["avg_queue"] == 3


def test_line_summary_sequential_definitions():
    S = station_summary(make_df(), 60.0)
    L = line_summary(S, planned_time_s(make_df(), 60.0))
    assert L["finished_goods"] == S.loc[2, "good_units"] == 54
    assert L["scrapped_units"] == 6
    assert L["total_production"] == 60
    assert L["units_entered"] == 120 and L["wip_units"] == 60
    assert L["defect_pct"] == pytest.approx(10.0)
    assert L["throughput_per_hr"] == pytest.approx(54.0)
    assert L["total_downtime_min"] == pytest.approx(6.0)
    assert L["ideal_line_rate_per_hr"] == pytest.approx(60.0)


def test_zero_production_edge_case():
    df = make_df()
    df[["production_count", "good_units", "defective_units", "busy_s", "utilization"]] = 0
    df["cycle_time"] = None
    S = station_summary(df, 60.0)
    assert (S["defect_pct"] == 0).all() and (S["throughput_per_hr"] == 0).all()
    assert S["avg_cycle_time_s"].tolist() == S["ideal_cycle_s"].tolist()    # falls back to ideal
    L = line_summary(S, 3600.0)
    assert L["throughput_per_hr"] == 0 and L["defect_pct"] == 0


def test_zero_downtime_edge_case():
    S = station_summary(run_headless(det_configs(), 120, seed=1, start_time=START), 60.0)
    assert (S["downtime_s"] == 0).all() and (S["downtime_pct"] == 0).all()
    assert (S["breakdown_events"] == 0).all()


def test_empty_dataframe_is_handled():
    empty = pd.DataFrame(columns=make_df().columns)
    S = station_summary(empty, 60.0)
    assert S.empty
    L = line_summary(S, 0.0)
    assert L["finished_goods"] == 0 and L["throughput_per_hr"] == 0
    assert planned_time_s(empty, 60.0) == 0
    assert throughput_timeseries(empty, 60.0).empty


def test_throughput_timeseries_units_per_hour():
    ts = throughput_timeseries(make_df(), 60.0, bucket_ticks=15)
    a = ts[ts["machine_name"] == "A"]
    assert len(a) == 4 and a["units_per_hr"].iloc[0] == pytest.approx(120.0)


def test_deterministic_line_matches_theory():
    df = run_headless(det_configs(), 480, seed=1, start_time=START)
    S = station_summary(df, 60.0)
    L = line_summary(S, 480 * 60.0)
    # welding (60 s) is the slowest station -> ~60 finished units per hour
    assert L["throughput_per_hr"] == pytest.approx(60.0, rel=0.05)
    assert not math.isnan(L["throughput_per_hr"])
