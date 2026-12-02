"""Smart Factory Production Bottleneck Detection & Process Optimization System.

Start with:  streamlit run app.py
"""
import streamlit as st

st.set_page_config(page_title="Smart Factory Optimizer", page_icon="🏭", layout="wide")

from dashboard import (bottleneck_analysis, history, machine_monitoring, oee_analytics,  # noqa: E402
                       optimization, overview, production_analytics)
from dashboard.components import disclaimer, inject_css, page_header  # noqa: E402
from dashboard.state import build_context, ensure_demo_data  # noqa: E402
from database import db  # noqa: E402

# page name -> (renderer, description, icon, show machine/time filters)
# Order matters: the sidebar groups (Operations 2, Analysis 3, Improvement 1, Records 1) follow it.
PAGES = {
    "Factory Overview": (overview.render, "Current condition of the production line at a glance.", ":material/dashboard:", False),
    "Live Machine Monitoring": (machine_monitoring.render, "Run the simulation and watch the five machines in real time.", ":material/monitor_heart:", False),
    "Production Line Analysis": (production_analytics.render, "Where capacity, time and units are lost along the line.", ":material/bar_chart:", True),
    "Bottleneck Detection": (bottleneck_analysis.render, "Which station limits the line, why, and what to improve.", ":material/track_changes:", False),
    "OEE & Performance Analytics": (oee_analytics.render, "Availability, performance and quality of every station.", ":material/speed:", True),
    "Process Optimization Simulator": (optimization.render, "Test machine improvements on a copy of the line and compare before and after.", ":material/tune:", False),
    "Production History": (history.render, "Stored simulation runs, their results and the underlying records.", ":material/history:", True),
}

LOGO = ('<svg width="30" height="30" viewBox="0 0 32 32" fill="none"><rect width="32" height="32" rx="7" fill="#2563EB"/>'
        '<path d="M6 24V14l6 4v-4l6 4v-4l6 4V8h2v16H6z" fill="#fff"/></svg>')


def main() -> None:
    inject_css()
    try:
        db.init_db()
        ensure_demo_data()
    except Exception as exc:  # database path not writable, corrupt file, ...
        st.error(f"Database could not be initialised: {exc}")
        st.stop()
    st.sidebar.markdown(f'<div class="brand">{LOGO}<b>Smart Factory</b></div>'
                        '<div class="bdesc">Bottleneck detection and process optimization for a simulated production line.</div>',
                        unsafe_allow_html=True)
    page = st.sidebar.radio("Navigation", list(PAGES), key="nav_page", label_visibility="collapsed",
                            format_func=lambda p: f"{PAGES[p][2]} {p}")
    render, description, _, filters = PAGES[page]
    page_header(page, description)
    disclaimer()
    ctx = build_context(filters)
    render(ctx)


main()
