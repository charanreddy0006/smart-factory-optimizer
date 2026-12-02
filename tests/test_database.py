import pytest

from database import db
from simulator.factory_simulator import FactorySimulator
from simulator.machine_config import configs_to_json
from tests.helpers import START, det_configs


@pytest.fixture()
def path(tmp_path):
    p = tmp_path / "test.db"
    db.init_db(p)
    return p


def _run_with_data(path, ticks=30):
    cfgs = det_configs()
    sim = FactorySimulator(cfgs, seed=1, start_time=START)
    rid = db.create_run("t", "live", 1, 60.0, START, configs_to_json(cfgs), db_path=path)
    recs = sim.run(ticks)
    db.insert_records(rid, recs, db_path=path)
    return rid, recs


def test_init_creates_tables_and_is_idempotent(path):
    db.init_db(path)
    assert db.list_runs(path).empty


def test_insert_and_read_back_exact_records(path):
    rid, recs = _run_with_data(path)
    df = db.get_records(rid, db_path=path)
    assert len(df) == len(recs) == 150
    assert df["production_count"].sum() == sum(r["production_count"] for r in recs)
    assert {"machine_id", "machine_name", "timestamp", "production_count", "good_units", "defective_units",
            "cycle_time", "downtime_s", "status", "utilization"} <= set(df.columns)


def test_filters_by_machine_time_and_tick(path):
    rid, _ = _run_with_data(path)
    assert set(db.get_records(rid, machine_ids=[2, 3], db_path=path)["machine_id"]) == {2, 3}
    df = db.get_records(rid, start=START.replace(minute=10), end=START.replace(minute=20), db_path=path)
    assert 0 < len(df) < 150
    assert db.get_records(rid, min_tick=25, db_path=path)["tick"].min() == 25
    assert db.max_tick(rid, path) == 30


def test_restart_does_not_destroy_records(path):
    rid, _ = _run_with_data(path)
    db.init_db(path)  # simulates application restart
    assert len(db.get_records(rid, db_path=path)) == 150


def test_reset_database_deletes_everything(path):
    _run_with_data(path)
    db.reset_database(path)
    assert db.list_runs(path).empty
    rid = db.create_run("again", "live", 1, 60.0, START, "[]", db_path=path)
    assert rid >= 1


def test_runs_listing_counts_and_finish(path):
    rid, _ = _run_with_data(path)
    db.finish_run(rid, path)
    row = db.list_runs(path).iloc[0]
    assert row["n_records"] == 150 and row["n_ticks"] == 30 and row["ended_at"] is not None


def test_delete_run_cascades(path):
    rid, _ = _run_with_data(path)
    db.delete_run(rid, path)
    assert db.get_records(rid, db_path=path).empty


def test_parameterised_queries_resist_injection(path):
    rid = db.create_run("x'); DROP TABLE runs;--", "live", 1, 60.0, START, "[]", db_path=path)
    assert db.get_run(rid, path)["label"] == "x'); DROP TABLE runs;--"
    assert len(db.list_runs(path)) == 1


def test_validation_and_empty_insert(path):
    with pytest.raises(ValueError):
        db.create_run("  ", "live", 1, 60.0, START, "[]", db_path=path)
    assert db.insert_records(1, [], db_path=path) == 0
    assert db.get_run(999, path) is None and db.max_tick(999, path) == 0


def test_db_path_is_configurable_via_environment(tmp_path, monkeypatch):
    target = tmp_path / "sub" / "env.db"
    monkeypatch.setenv("SMART_FACTORY_DB", str(target))
    db.init_db()
    assert target.exists()
