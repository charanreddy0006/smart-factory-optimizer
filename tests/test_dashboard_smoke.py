"""Streamlit smoke tests: every navigation page must render without exceptions."""
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

PAGES = ["Factory Overview", "Live Machine Monitoring", "Production Line Analysis", "Bottleneck Detection",
         "OEE & Performance Analytics", "Process Optimization Simulator", "Production History"]


@pytest.fixture()
def app(tmp_path, monkeypatch):
    monkeypatch.setenv("SMART_FACTORY_DB", str(tmp_path / "ui.db"))
    at = AppTest.from_file(str(Path(__file__).resolve().parent.parent / "app.py"), default_timeout=90)
    at.run()
    assert not at.exception, at.exception
    return at


def test_first_start_creates_demo_run_and_shows_overview(app):
    assert app.header[0].value == "Factory Overview"
    assert any("Bottleneck" in e.value for e in app.error)
    assert any("SIMULATED" in i.value for i in app.info)


@pytest.mark.parametrize("page", PAGES)
def test_every_page_renders(app, page):
    app.sidebar.radio(key="nav_page").set_value(page).run()
    assert not app.exception, app.exception
    assert app.header[0].value == page


def test_live_simulation_controls(app):
    app.sidebar.radio(key="nav_page").set_value("Live Machine Monitoring").run()
    start = [b for b in app.button if "Start" in b.label][0]
    start.click().run()
    assert not app.exception, app.exception
    assert app.session_state["live_run_id"] is not None
    assert app.session_state["sim"].state == "running"
    pause = [b for b in app.button if "Pause" in b.label][0]
    pause.click().run()
    assert app.session_state["sim"].state == "paused"
    [b for b in app.button if "Stop" in b.label][0].click().run()
    assert app.session_state["sim"].state == "stopped"
    [b for b in app.button if "Reset" in b.label][0].click().run()
    assert app.session_state["sim"].state == "ready" and not app.exception


def test_optimization_simulation_runs(app):
    app.sidebar.radio(key="nav_page").set_value("Process Optimization Simulator").run()
    [b for b in app.button if "recommended" in b.label][0].click().run()
    [b for b in app.button if "Run before" in b.label][0].click().run()
    assert not app.exception, app.exception
    assert any("Before vs after" in s.value for s in app.subheader)


def test_database_reset_requires_confirmation(app):
    app.sidebar.radio(key="nav_page").set_value("Production History").run()
    reset = [b for b in app.button if b.label == "Reset database"][0]
    assert reset.disabled


def test_loaded_recommendation_changes_inputs_and_results(app):
    """Regression: 'Load recommended changes' must fill the controls and change the simulated result."""
    app.sidebar.radio(key="nav_page").set_value("Process Optimization Simulator").run()
    [b for b in app.button if "recommended" in b.label][0].click().run()
    cycle = [n for n in app.number_input if n.label == "Cycle time (s)"][0]
    assert cycle.value < 55                       # bottleneck cycle time reduced from the 55 s baseline
    [b for b in app.button if "Run before" in b.label][0].click().run()
    assert not app.exception, app.exception
    res = app.session_state["opt_result_1"]
    assert res.after["throughput_per_hr"] > res.before["throughput_per_hr"]


def test_reset_scenario_returns_to_baseline(app):
    app.sidebar.radio(key="nav_page").set_value("Process Optimization Simulator").run()
    [b for b in app.button if "recommended" in b.label][0].click().run()
    [b for b in app.button if "Reset scenario" in b.label][0].click().run()
    assert [n for n in app.number_input if n.label == "Cycle time (s)"][0].value == 55
