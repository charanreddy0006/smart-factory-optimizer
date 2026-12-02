"""SQLite schema definition (table and column names)."""
from __future__ import annotations

RUN_COLUMNS = ["run_id", "label", "source", "created_at", "ended_at", "seed",
               "tick_seconds", "start_time", "config_json"]

RECORD_DB_COLUMNS = [
    "run_id", "tick", "timestamp", "machine_id", "machine_name", "production_count",
    "good_units", "defective_units", "cycle_time", "ideal_cycle_time", "downtime_s",
    "status", "utilization", "busy_s", "starved_s", "blocked_s", "queue_length",
]

SCHEMA = [
    """
    CREATE TABLE IF NOT EXISTS runs (
        run_id        INTEGER PRIMARY KEY AUTOINCREMENT,
        label         TEXT NOT NULL,
        source        TEXT NOT NULL DEFAULT 'live',
        created_at    TEXT NOT NULL,
        ended_at      TEXT,
        seed          INTEGER,
        tick_seconds  REAL NOT NULL,
        start_time    TEXT NOT NULL,
        config_json   TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS machine_records (
        id                INTEGER PRIMARY KEY AUTOINCREMENT,
        run_id            INTEGER NOT NULL REFERENCES runs(run_id) ON DELETE CASCADE,
        tick              INTEGER NOT NULL,
        timestamp         TEXT NOT NULL,
        machine_id        INTEGER NOT NULL,
        machine_name      TEXT NOT NULL,
        production_count  INTEGER NOT NULL,
        good_units        INTEGER NOT NULL,
        defective_units   INTEGER NOT NULL,
        cycle_time        REAL,
        ideal_cycle_time  REAL NOT NULL,
        downtime_s        REAL NOT NULL,
        status            TEXT NOT NULL,
        utilization       REAL NOT NULL,
        busy_s            REAL NOT NULL,
        starved_s         REAL NOT NULL,
        blocked_s         REAL NOT NULL,
        queue_length      INTEGER NOT NULL
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_records_run ON machine_records (run_id, tick, machine_id)",
]
