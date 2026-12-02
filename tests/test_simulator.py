import pytest

from simulator.factory_simulator import (STATE_PAUSED, STATE_READY, STATE_RUNNING, STATE_STOPPED,
                                         RECORD_COLUMNS, FactorySimulator, run_headless)
from simulator.machine_config import (ALL_STATUSES, MachineConfig, configs_from_json, configs_to_json,
                                      default_configs)
from tests.helpers import START, det_configs


def test_default_line_has_five_stations_in_order():
    cfgs = default_configs()
    assert [c.name for c in cfgs] == ["Cutting", "Drilling", "Welding", "Assembly", "Packaging"]
    assert [c.machine_id for c in cfgs] == [1, 2, 3, 4, 5]


def test_lifecycle_start_pause_resume_stop_reset():
    sim = FactorySimulator(det_configs(), seed=1, start_time=START)
    assert sim.state == STATE_READY and sim.step() == []
    sim.start(); assert sim.state == STATE_RUNNING
    assert len(sim.step()) == 5
    sim.pause(); assert sim.state == STATE_PAUSED and sim.step() == []
    sim.resume(); assert sim.state == STATE_RUNNING
    sim.stop(); assert sim.state == STATE_STOPPED and sim.step() == []
    with pytest.raises(ValueError):
        sim.start()
    sim.reset(); assert sim.state == STATE_READY and sim.tick == 0


def test_invalid_transitions_raise():
    sim = FactorySimulator(det_configs(), seed=1)
    with pytest.raises(ValueError):
        sim.pause()
    with pytest.raises(ValueError):
        sim.resume()
    with pytest.raises(ValueError):
        sim.stop()


def test_records_have_all_fields_and_valid_values():
    df = run_headless(default_configs(), 60, seed=3, start_time=START)
    assert list(df.columns) == RECORD_COLUMNS
    assert len(df) == 60 * 5
    assert set(df["status"]) <= set(ALL_STATUSES)
    assert (df["production_count"] == df["good_units"] + df["defective_units"]).all()
    assert df["utilization"].between(0, 1.000001).all()
    assert (df["downtime_s"] >= 0).all() and (df["queue_length"] >= 0).all()


def test_same_seed_is_reproducible_and_different_seed_differs():
    a = run_headless(default_configs(), 200, seed=5, start_time=START)
    b = run_headless(default_configs(), 200, seed=5, start_time=START)
    c = run_headless(default_configs(), 200, seed=6, start_time=START)
    assert a.equals(b)
    assert not a["production_count"].equals(c["production_count"])


def test_units_flow_sequentially_and_are_conserved():
    cfgs = det_configs(defect_rate=0.05)
    sim = FactorySimulator(cfgs, seed=11, start_time=START)
    recs = sim.run(300)
    import pandas as pd
    df = pd.DataFrame(recs)
    tot = df.groupby("machine_id")[["production_count", "good_units"]].sum()
    snap = sim.snapshot()
    for i in range(4):  # units that left station i must be in buffer i+1 or already pulled by i+1
        left = tot.loc[i + 1, "good_units"] - (1 if snap[i]["waiting"] else 0)
        pulled = tot.loc[i + 2, "production_count"] + (1 if snap[i + 1]["in_progress"] else 0)
        assert left == snap[i + 1]["queue"] + pulled
    # no station can process more than the one before it (accounting for scrap)
    assert all(tot.loc[i + 2, "production_count"] <= tot.loc[i + 1, "good_units"] for i in range(4))


def test_buffer_limit_is_respected_and_blocking_occurs():
    df = run_headless(det_configs(), 200, seed=2, start_time=START)
    assert df["queue_length"].max() <= 10
    assert df[df["machine_id"] == 1]["blocked_s"].sum() > 0       # Cutting blocked by slow Welding
    assert df[df["machine_id"] == 5]["starved_s"].sum() > 0       # Packaging starved


def test_random_breakdowns_occur_and_cost_downtime():
    cfgs = det_configs(mtbf_min=20.0, mttr_min=5.0)
    df = run_headless(cfgs, 400, seed=4, start_time=START)
    assert (df["status"] == "Breakdown").any()
    bd = df[df["status"] == "Breakdown"]
    assert (bd["production_count"] == 0).all() and (bd["downtime_s"] == 60).all()


def test_no_breakdowns_when_reliable():
    df = run_headless(det_configs(), 300, seed=4, start_time=START)
    assert not (df["status"] == "Breakdown").any() and df["downtime_s"].sum() == 0


def test_defects_follow_configured_rate():
    df = run_headless(det_configs(defect_rate=0.2), 600, seed=9, start_time=START)
    s = df[df["machine_id"] == 1]
    rate = s["defective_units"].sum() / s["production_count"].sum()
    assert 0.12 < rate < 0.28


def test_preventive_maintenance_produces_maintenance_status():
    cfgs = det_configs(pm_interval_min=30.0, pm_duration_min=5.0)
    df = run_headless(cfgs, 300, seed=1, start_time=START)
    assert (df["status"] == "Maintenance").any()


def test_variable_cycle_times():
    df = run_headless(default_configs(), 200, seed=8, start_time=START)
    assert df[df["machine_id"] == 1]["cycle_time"].dropna().nunique() > 5


def test_configure_validates_and_applies():
    sim = FactorySimulator(det_configs(), seed=1)
    sim.configure(3, cycle_time_s=40)
    assert sim.configs[2].cycle_time_s == 40
    for bad in ({"cycle_time_s": -1}, {"defect_rate": 2}, {"mtbf_min": 0}, {"nope": 1}, {"machine_id": 9},
                {"pm_interval_min": 5}):
        with pytest.raises(ValueError):
            sim.configure(3, **bad)
    with pytest.raises(ValueError):
        sim.configure(99, cycle_time_s=10)


def test_config_roundtrip_and_validation():
    cfgs = default_configs()
    assert configs_from_json(configs_to_json(cfgs)) == cfgs
    with pytest.raises(ValueError):
        MachineConfig(machine_id=0, name="x", cycle_time_s=10)
    with pytest.raises(ValueError):
        MachineConfig(machine_id=1, name=" ", cycle_time_s=10)
    assert default_configs()[0].capacity_per_hour == pytest.approx(120.0)


def test_zero_ticks_gives_empty_frame_with_columns():
    df = run_headless(default_configs(), 0, seed=1)
    assert df.empty and list(df.columns) == RECORD_COLUMNS
