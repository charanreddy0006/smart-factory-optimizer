import pandas as pd
import pytest

from analytics.bottleneck_detector import (DRIVER_BOTH, DRIVER_CYCLE, DRIVER_DOWNTIME, WEIGHTS, detect_bottleneck)
from analytics.production_metrics import station_summary
from simulator.factory_simulator import run_headless
from simulator.machine_config import default_configs
from tests.helpers import START, det_configs


def test_weights_sum_to_one():
    assert sum(WEIGHTS.values()) == pytest.approx(1.0)


def test_detects_slowest_station_in_deterministic_line():
    df = run_headless(det_configs(), 480, seed=1, start_time=START)
    r = detect_bottleneck(df, 60.0)
    assert r.detected and r.machine_name == "Welding" and r.machine_id == 3
    assert r.primary_driver == DRIVER_CYCLE
    assert r.agrees_with_capacity_view and r.confidence in {"high", "medium"}
    assert any("cycle time" in x for x in r.reasons) and r.recommended_action


def test_does_not_simply_pick_lowest_production_count():
    """Packaging produces the fewest units (starved) but is NOT the bottleneck."""
    df = run_headless(det_configs(), 480, seed=1, start_time=START)
    S = station_summary(df, 60.0)
    lowest_count = S["total_units"].idxmin()
    r = detect_bottleneck(df, 60.0, S)
    assert r.machine_id == 3
    assert S.loc[5, "total_units"] <= S.loc[3, "total_units"]   # packaging is starved by welding
    assert S.loc[lowest_count, "total_units"] <= S.loc[3, "total_units"]


def test_downtime_driven_bottleneck_is_found_even_with_fast_cycle():
    # Drilling is faster than Welding on paper (30 s vs 45 s) but is down roughly half the time.
    cfgs = det_configs(cycles=(20, 30, 45, 25, 15))
    cfgs[1] = type(cfgs[1])(**{**cfgs[1].to_dict(), "mtbf_min": 15.0, "mttr_min": 15.0})
    df = run_headless(cfgs, 900, seed=3, start_time=START)
    r = detect_bottleneck(df, 60.0)
    assert r.machine_name == "Drilling"
    assert r.primary_driver in (DRIVER_DOWNTIME,)
    assert r.downtime_loss_units > 0
    assert r.effective_capacity_per_hr < 3600 / 45     # below welding's capacity


def test_default_factory_bottleneck_is_welding():
    df = run_headless(default_configs(), 480, seed=42, start_time=START)
    r = detect_bottleneck(df, 60.0)
    assert r.machine_name == "Welding"
    assert r.headroom_units_per_hr >= 0 and r.effective_capacity_per_hr > 0


def test_comparison_table_contents():
    df = run_headless(det_configs(), 240, seed=1, start_time=START)
    r = detect_bottleneck(df, 60.0)
    assert len(r.comparison) == 5
    assert {"effective_capacity_per_hr", "avg_queue", "downstream_starved_pct", "score", "rank"} <= set(r.comparison.columns)
    assert r.comparison["rank"].min() == 1 and r.comparison.loc[3, "rank"] == 1
    assert r.comparison["score"].between(0, 1).all()


def test_insufficient_data_is_reported_not_guessed():
    df = run_headless(det_configs(), 5, seed=1, start_time=START)
    r = detect_bottleneck(df, 60.0)
    assert not r.detected and "Insufficient" in r.message
    assert not detect_bottleneck(pd.DataFrame(), 60.0).detected


def test_zero_production_does_not_crash():
    df = run_headless(det_configs(), 50, seed=1, start_time=START)
    df[["production_count", "good_units", "defective_units"]] = 0
    r = detect_bottleneck(df, 60.0)
    assert not r.detected
