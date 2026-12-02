"""SQLite persistence layer (plain ``sqlite3`` + Pandas, parameterised queries only).

Run ``python -m database.db --init`` to create the database file manually.
Records are grouped in *runs*; restarting the application never deletes data,
only :func:`reset_database` does.
"""
from __future__ import annotations

import argparse
import sqlite3
from contextlib import closing, contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Iterator, Sequence

import pandas as pd

from config import get_db_path
from database.models import RECORD_DB_COLUMNS, SCHEMA


def _path(db_path: str | Path | None) -> Path:
    return Path(db_path) if db_path else get_db_path()


@contextmanager
def connect(db_path: str | Path | None = None) -> Iterator[sqlite3.Connection]:
    """Open a connection with foreign keys on; commits on success, rolls back on error."""
    path = _path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        with conn:
            yield conn
    finally:
        conn.close()


def init_db(db_path: str | Path | None = None) -> Path:
    """Create tables if they do not exist (existing data is preserved)."""
    with connect(db_path) as conn:
        for statement in SCHEMA:
            conn.execute(statement)
    return _path(db_path)


def reset_database(db_path: str | Path | None = None) -> None:
    """Delete ALL stored runs and records (caller must obtain user confirmation)."""
    with connect(db_path) as conn:
        conn.execute("DROP TABLE IF EXISTS machine_records")
        conn.execute("DROP TABLE IF EXISTS runs")
    init_db(db_path)


def create_run(label: str, source: str, seed: int | None, tick_seconds: float,
               start_time: datetime, config_json: str,
               db_path: str | Path | None = None) -> int:
    if not str(label).strip():
        raise ValueError("label must not be empty")
    with connect(db_path) as conn:
        cur = conn.execute(
            "INSERT INTO runs (label, source, created_at, seed, tick_seconds, start_time, config_json) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (label, source, datetime.now().isoformat(timespec="seconds"), seed,
             float(tick_seconds), start_time.isoformat(timespec="seconds"), config_json),
        )
        return int(cur.lastrowid)


def finish_run(run_id: int, db_path: str | Path | None = None) -> None:
    with connect(db_path) as conn:
        conn.execute("UPDATE runs SET ended_at = ? WHERE run_id = ? AND ended_at IS NULL",
                     (datetime.now().isoformat(timespec="seconds"), run_id))


def update_run_config(run_id: int, config_json: str, db_path: str | Path | None = None) -> None:
    with connect(db_path) as conn:
        conn.execute("UPDATE runs SET config_json = ? WHERE run_id = ?", (config_json, run_id))


def delete_run(run_id: int, db_path: str | Path | None = None) -> None:
    with connect(db_path) as conn:
        conn.execute("DELETE FROM runs WHERE run_id = ?", (run_id,))


def insert_records(run_id: int, records: Sequence[dict[str, Any]],
                   db_path: str | Path | None = None) -> int:
    """Insert simulator records for a run. Returns the number of rows written."""
    if not records:
        return 0
    rows = [(run_id, *[r[c] for c in RECORD_DB_COLUMNS[1:]]) for r in records]
    placeholders = ", ".join("?" for _ in RECORD_DB_COLUMNS)
    with connect(db_path) as conn:
        conn.executemany(
            f"INSERT INTO machine_records ({', '.join(RECORD_DB_COLUMNS)}) VALUES ({placeholders})",
            rows,
        )
    return len(rows)


def list_runs(db_path: str | Path | None = None) -> pd.DataFrame:
    """All runs (newest first) with their record counts."""
    with closing(sqlite3.connect(str(_path(db_path)))) as conn:
        return pd.read_sql_query(
            "SELECT r.*, COALESCE(c.n, 0) AS n_records, COALESCE(c.max_tick, 0) AS n_ticks "
            "FROM runs r LEFT JOIN (SELECT run_id, COUNT(*) AS n, MAX(tick) AS max_tick "
            "FROM machine_records GROUP BY run_id) c ON c.run_id = r.run_id "
            "ORDER BY r.run_id DESC", conn)


def get_run(run_id: int, db_path: str | Path | None = None) -> dict[str, Any] | None:
    with connect(db_path) as conn:
        row = conn.execute("SELECT * FROM runs WHERE run_id = ?", (run_id,)).fetchone()
    return dict(row) if row else None


def max_tick(run_id: int, db_path: str | Path | None = None) -> int:
    with connect(db_path) as conn:
        row = conn.execute("SELECT MAX(tick) AS m FROM machine_records WHERE run_id = ?",
                           (run_id,)).fetchone()
    return int(row["m"]) if row and row["m"] is not None else 0


def get_records(run_id: int, machine_ids: Sequence[int] | None = None,
                start: datetime | None = None, end: datetime | None = None,
                min_tick: int | None = None, db_path: str | Path | None = None) -> pd.DataFrame:
    """Load records of a run, optionally filtered by machine, time range or minimum tick."""
    sql = f"SELECT {', '.join(RECORD_DB_COLUMNS)} FROM machine_records WHERE run_id = ?"
    params: list[Any] = [run_id]
    if machine_ids:
        sql += f" AND machine_id IN ({', '.join('?' for _ in machine_ids)})"
        params.extend(int(m) for m in machine_ids)
    if start is not None:
        sql += " AND timestamp >= ?"
        params.append(start.isoformat(timespec="seconds"))
    if end is not None:
        sql += " AND timestamp <= ?"
        params.append(end.isoformat(timespec="seconds"))
    if min_tick is not None:
        sql += " AND tick >= ?"
        params.append(int(min_tick))
    sql += " ORDER BY tick, machine_id"
    with closing(sqlite3.connect(str(_path(db_path)))) as conn:
        df = pd.read_sql_query(sql, conn, params=params)
    if not df.empty:
        df["timestamp"] = pd.to_datetime(df["timestamp"])
    return df


def main() -> None:
    parser = argparse.ArgumentParser(description="Smart Factory database utility")
    parser.add_argument("--init", action="store_true", help="create the database and tables")
    args = parser.parse_args()
    if args.init:
        print(f"Database ready at: {init_db()}")
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
