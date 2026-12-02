# Architecture

## Layers
| Layer | Package | Responsibility | Depends on |
|-------|---------|----------------|-----------|
| Simulation | `simulator/` | Generate per-minute machine records for 5 sequential stations | `config` |
| Persistence | `database/` | SQLite schema, parameterised reads/writes, reset | `config` |
| Analytics | `analytics/` | KPIs, OEE, bottleneck detection (pure Pandas/NumPy functions) | `simulator.machine_config` (status labels) |
| Optimization | `optimization/` | Rule-based recommendations, what-if scenario comparison | simulator, analytics |
| Presentation | `dashboard/`, `app.py` | Streamlit pages, charts, session state | all of the above |

The analytics layer is stateless: every function takes a DataFrame and returns numbers/DataFrames, which makes
it fully unit-testable without Streamlit or a database.

## Data flow
1. `FactorySimulator.step()` advances one tick (1 simulated minute) and returns one record per machine.
2. The dashboard (live mode) or `run_headless()` (demo run / scenarios) collects the records.
3. `database.db.insert_records()` stores them in `machine_records`, grouped by a row in `runs`
   (label, seed, tick length, start time, machine configuration as JSON).
4. On every page load `dashboard/state.build_context()` reads the selected run from SQLite, applies the sidebar
   filters (machine, time range) and computes `station_summary → line_summary → OEE → bottleneck` once.
5. Pages render the precomputed context; the optimisation page additionally runs new headless simulations.

## Database schema
`runs(run_id, label, source, created_at, ended_at, seed, tick_seconds, start_time, config_json)`
`machine_records(id, run_id → runs, tick, timestamp, machine_id, machine_name, production_count, good_units,
defective_units, cycle_time, ideal_cycle_time, downtime_s, status, utilization, busy_s, starved_s, blocked_s,
queue_length)`. Deleting a run cascades to its records. The dashboard shows only values read from these tables.

## Simulator state machine
`ready → running ⇄ paused → stopped`; `reset()` returns to `ready` from any state. A stopped simulation cannot be
restarted without reset, which keeps each stored run a single contiguous experiment.

## Live view
The monitoring page wraps its live panel in `st.fragment(run_every=2)` while the simulator is running. Each refresh
advances N ticks (speed selector), writes them to SQLite and redraws, without re-running the whole page.

## Design decisions
- Plain `sqlite3` + Pandas instead of SQLAlchemy: small schema, fewer dependencies (SQLAlchemy was optional).
- Records contain `ideal_cycle_time` so KPIs stay correct if parameters are edited mid-run.
- Scenario comparison uses the same seeds for baseline and modified line, averaged over replications.
