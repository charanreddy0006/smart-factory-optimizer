import pytest

from analytics.bottleneck_detector import detect_bottleneck
from analytics.production_metrics import station_summary
from optimization.process_optimizer import (SIMULATION_DISCLAIMER, apply_changes, compare_scenarios,
                                            generate_recommendations, merge_changes, run_scenario)
from simulator.factory_simulator import run_headless
from simulator.machine_config import default_configs
from tests.helpers import START, det_configs


def _analysis(cfgs, ticks=480, seed=42):
    df = run_headless(cfgs, ticks, seed, start_time=START)
    S = station_summary(df, 60.0)
    return S, detect_bottleneck(df, 60.0, S)


def test_recommendations_target_the_bottleneck_first():
    cfgs = default_configs()
    S, bn = _analysis(cfgs)
    recs = generate_recommendations(S, bn, cfgs)
    assert recs[0].priority == 1 and recs[0].station == "Welding"
    assert recs[0].changes[3]["cycle_time_s"] < 55
    cats = {r.category for r in recs}
    assert "Balance production capacity" in cats and "Schedule preventive maintenance" in cats
    assert "Reduce unnecessary idle time" in cats
    assert [r.priority for r in recs] == sorted(r.priority for r in recs)


def test_downtime_rule_fires_for_excessive_downtime():
    cfgs = det_configs(mtbf_min=15.0, mttr_min=15.0)
    S, bn = _analysis(cfgs, 600, 3)
    recs = generate_recommendations(S, bn, cfgs)
    assert any(r.category in ("Reduce downtime", "Reduce excessive downtime") for r in recs)


def test_no_data_gives_no_recommendations():
    import pandas as pd
    assert generate_recommendations(pd.DataFrame(), detect_bottleneck(pd.DataFrame(), 60.0), default_configs()) == []


def test_apply_changes_validates_and_does_not_mutate():
    cfgs = default_configs()
    new = apply_changes(cfgs, {3: {"cycle_time_s": 40.0}})
    assert new[2].cycle_time_s == 40.0 and cfgs[2].cycle_time_s == 55
    with pytest.raises(ValueError):
        apply_changes(cfgs, {3: {"cycle_time_s": -5}})
    with pytest.raises(ValueError):
        apply_changes(cfgs, {9: {"cycle_time_s": 5}})


def test_merge_changes_combines_recommendations():
    cfgs = default_configs()
    S, bn = _analysis(cfgs)
    merged = merge_changes(generate_recommendations(S, bn, cfgs))
    assert 3 in merged and "cycle_time_s" in merged[3]
    assert apply_changes(cfgs, merged)


def test_scenario_throughput_matches_theory():
    r = run_scenario(det_configs(), ticks=480, seed=1, replications=2)
    assert r["throughput_per_hr"] == pytest.approx(60.0, rel=0.05)
    assert r["bottleneck"] == "Welding" and r["total_downtime_min"] == 0


def test_improving_bottleneck_increases_throughput():
    base = det_configs()
    new = apply_changes(base, {3: {"cycle_time_s": 40.0}})   # welding 60 -> 40 s, next limit drilling 30 s... welding stays slowest
    res = compare_scenarios(base, new, ticks=480, seed=1, replications=2)
    assert res.after["throughput_per_hr"] > res.before["throughput_per_hr"] * 1.3
    assert res.after["throughput_per_hr"] == pytest.approx(90.0, rel=0.06)
    assert not res.bottleneck_changed
    assert res.table.loc[0, "Change"] > 0
    assert res.disclaimer == SIMULATION_DISCLAIMER and "NOT measured" in res.disclaimer


def test_bottleneck_shifts_after_large_improvement():
    base = det_configs()
    new = apply_changes(base, {3: {"cycle_time_s": 20.0}})   # welding now faster than drilling (30 s)
    res = compare_scenarios(base, new, ticks=480, seed=1, replications=2)
    assert res.before["bottleneck"] == "Welding" and res.after["bottleneck"] == "Drilling"
    assert res.bottleneck_changed
    assert res.after["throughput_per_hr"] == pytest.approx(120.0, rel=0.06)


def test_preventive_maintenance_scenario_runs():
    base = default_configs()
    new = apply_changes(base, {i: {"pm_interval_min": 120.0, "pm_duration_min": 5.0} for i in range(1, 6)})
    res = compare_scenarios(base, new, ticks=480, seed=5, replications=3)
    assert res.after["total_downtime_min"] >= 0 and len(res.station_table) == 5


def test_no_change_scenario_gives_zero_difference():
    base = default_configs()
    res = compare_scenarios(base, base, ticks=240, seed=2, replications=2)
    assert res.table.loc[0, "Change"] == 0 and not res.bottleneck_changed


def test_scenario_input_validation():
    with pytest.raises(ValueError):
        run_scenario(default_configs(), ticks=5)
    with pytest.raises(ValueError):
        run_scenario(default_configs(), replications=0)
