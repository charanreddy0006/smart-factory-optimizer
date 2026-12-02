import pandas as pd
import pytest

from analytics.oee_calculator import compute_oee, line_oee, oee_by_period, station_oee
from analytics.production_metrics import line_summary, planned_time_s, station_summary
from simulator.factory_simulator import run_headless
from tests.helpers import START, det_configs


def test_oee_hand_calculation():
    # planned 3600 s, downtime 360 s -> A = 0.9 ; ideal work 2430 s / operating 3240 s -> P = 0.75
    # 100 units, 95 good -> Q = 0.95 ; OEE = 0.9 * 0.75 * 0.95
    r = compute_oee(3600, 360, 2430, 100, 95)
    assert r.availability == pytest.approx(0.9)
    assert r.performance == pytest.approx(0.75)
    assert r.quality == pytest.approx(0.95)
    assert r.oee == pytest.approx(0.64125)
    assert r.oee == pytest.approx(r.availability * r.performance * r.quality)


def test_oee_perfect_machine():
    r = compute_oee(3600, 0, 3600, 120, 120)
    assert (r.availability, r.performance, r.quality, r.oee) == (1.0, 1.0, 1.0, 1.0)


def test_oee_zero_denominators_are_safe():
    assert compute_oee(0, 0, 0, 0, 0).oee == 0.0                  # no planned time
    assert compute_oee(3600, 3600, 100, 10, 10).performance == 0.0 # no operating time
    assert compute_oee(3600, 0, 0, 0, 0).quality == 0.0           # no units
    assert compute_oee(3600, 0, 0, 0, 0).availability == 1.0      # zero downtime


def test_oee_components_are_clamped_to_0_1():
    r = compute_oee(3600, 5000, 9999, 10, 20)
    assert 0 <= r.availability <= 1 and 0 <= r.performance <= 1 and 0 <= r.quality <= 1


def test_station_and_line_oee_from_simulation():
    df = run_headless(det_configs(), 480, seed=1, start_time=START)
    S = station_summary(df, 60.0)
    so = station_oee(S)
    assert (so["availability"] == 1.0).all() and (so["quality"] == 1.0).all()
    assert so.loc[3, "performance"] > 0.95          # welding: bottleneck is almost always busy
    assert so.loc[5, "performance"] < 0.4           # packaging: starved most of the time
    L = line_summary(S, planned_time_s(df, 60.0))
    lo = line_oee(S, L)
    assert lo.performance == pytest.approx(60 / 60.0, abs=0.06)
    assert 0 < lo.oee <= 1


def test_line_oee_empty():
    assert line_oee(pd.DataFrame(), {}).oee == 0.0
    assert station_oee(pd.DataFrame()).empty


def test_oee_by_period_shape_and_range():
    df = run_headless(det_configs(), 180, seed=1, start_time=START)
    p = oee_by_period(df, 60.0, 60)
    assert len(p) == 3 * 5 and p["oee"].between(0, 1).all()
    assert oee_by_period(df.iloc[0:0], 60.0).empty
