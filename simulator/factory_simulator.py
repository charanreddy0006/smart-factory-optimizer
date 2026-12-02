"""Discrete-time simulator of a five-station sequential production line.

Model summary (full details in docs/methodology.md):

* One tick = ``tick_seconds`` of factory time (default 60 s).
* Raw material is unlimited at station 1. Every later station takes units from
  the finite input buffer fed by the previous station, so units flow strictly
  Cutting -> Drilling -> Welding -> Assembly -> Packaging.
* A station is *starved* when its input buffer is empty and *blocked* when its
  finished unit cannot enter the full buffer of the next station.
* Processing times are log-normal around the nominal cycle time.
* Defective units are scrapped at the station that produced them.
* Breakdowns are random (exponential time between failures, gamma repair
  times). Optional preventive maintenance (PM) adds planned stops but lowers the
  breakdown hazard.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

import numpy as np
import pandas as pd

from config import TICK_SECONDS
from simulator.machine_config import (
    STATUS_BREAKDOWN,
    STATUS_IDLE,
    STATUS_MAINTENANCE,
    STATUS_RUNNING,
    MachineConfig,
    default_configs,
)

STATE_READY = "ready"
STATE_RUNNING = "running"
STATE_PAUSED = "paused"
STATE_STOPPED = "stopped"

RECORD_COLUMNS = [
    "tick", "timestamp", "machine_id", "machine_name", "production_count",
    "good_units", "defective_units", "cycle_time", "ideal_cycle_time",
    "downtime_s", "status", "utilization", "busy_s", "starved_s", "blocked_s",
    "queue_length",
]

# Assumption: preventive maintenance halves the breakdown hazard.
PM_HAZARD_FACTOR = 0.5


@dataclass
class _Station:
    """Mutable runtime state of one station."""

    queue: int = 0
    remaining: float | None = None   # seconds left on the unit in process
    cycle_cur: float = 0.0
    waiting: bool = False            # finished good unit waiting for buffer space
    breakdown_left: int = 0
    maint_left: int = 0
    since_service_s: float = 0.0
    last_busy: float = 1.0           # busy fraction of the previous tick
    last_status: str = STATUS_IDLE


class FactorySimulator:
    """Sequential production line simulator with start/pause/resume/stop/reset."""

    def __init__(
        self,
        configs: list[MachineConfig] | None = None,
        tick_seconds: float = TICK_SECONDS,
        seed: int | None = None,
        start_time: datetime | None = None,
    ) -> None:
        if tick_seconds <= 0:
            raise ValueError("tick_seconds must be positive")
        self.configs: list[MachineConfig] = list(configs) if configs else default_configs()
        ids = [c.machine_id for c in self.configs]
        if ids != list(range(1, len(ids) + 1)):
            raise ValueError("machine_ids must be 1..N in line order")
        self.tick_seconds = float(tick_seconds)
        self.seed = int(seed) if seed is not None else int(np.random.SeedSequence().entropy % (2**31))
        self.start_time = start_time or datetime.now().replace(hour=6, minute=0, second=0, microsecond=0)
        self._init_runtime()

    # ------------------------------------------------------------------ state
    def _init_runtime(self) -> None:
        seqs = np.random.SeedSequence(self.seed).spawn(len(self.configs))
        self._rngs = [np.random.default_rng(s) for s in seqs]
        self._st = [_Station() for _ in self.configs]
        self.tick = 0
        self.state = STATE_READY

    def start(self) -> None:
        """Start a fresh simulation (state ``ready``). Use ``resume`` after a pause."""
        if self.state == STATE_READY:
            self.state = STATE_RUNNING
        elif self.state == STATE_PAUSED:
            self.state = STATE_RUNNING
        elif self.state == STATE_STOPPED:
            raise ValueError("Simulation was stopped; call reset() before starting again")

    def pause(self) -> None:
        if self.state != STATE_RUNNING:
            raise ValueError(f"Cannot pause from state '{self.state}'")
        self.state = STATE_PAUSED

    def resume(self) -> None:
        if self.state != STATE_PAUSED:
            raise ValueError(f"Cannot resume from state '{self.state}'")
        self.state = STATE_RUNNING

    def stop(self) -> None:
        if self.state not in (STATE_RUNNING, STATE_PAUSED):
            raise ValueError(f"Cannot stop from state '{self.state}'")
        self.state = STATE_STOPPED

    def reset(self, seed: int | None = None) -> None:
        """Return to the initial state (keeps the current machine configuration)."""
        if seed is not None:
            self.seed = int(seed)
        self._init_runtime()

    def configure(self, machine_id: int, /, **changes: Any) -> MachineConfig:
        """Change parameters of one machine. Values are validated."""
        from dataclasses import replace

        idx = self._index(machine_id)
        if "machine_id" in changes:
            raise ValueError("machine_id cannot be changed")
        valid = set(self.configs[idx].to_dict())
        unknown = set(changes) - valid
        if unknown:
            raise ValueError(f"Unknown parameter(s): {sorted(unknown)}")
        if "buffer_capacity" in changes:
            changes["buffer_capacity"] = int(changes["buffer_capacity"])
        new_cfg = replace(self.configs[idx], **changes)  # validates in __post_init__
        self.configs[idx] = new_cfg
        return new_cfg

    def _index(self, machine_id: int) -> int:
        for i, c in enumerate(self.configs):
            if c.machine_id == machine_id:
                return i
        raise ValueError(f"Unknown machine_id {machine_id}")

    # ------------------------------------------------------------- simulation
    def step(self) -> list[dict[str, Any]]:
        """Advance one tick. Returns one record per machine (empty unless running)."""
        if self.state != STATE_RUNNING:
            return []
        outcomes: list[dict[str, Any]] = [{}] * len(self.configs)
        # Downstream first: frees buffer space before upstream tries to release.
        for i in reversed(range(len(self.configs))):
            outcomes[i] = self._step_station(i)
        self.tick += 1
        ts = (self.start_time + timedelta(seconds=self.tick * self.tick_seconds)).isoformat(timespec="seconds")
        records = []
        for i, (cfg, o) in enumerate(zip(self.configs, outcomes)):
            self._st[i].last_status = o["status"]
            records.append({
                "tick": self.tick,
                "timestamp": ts,
                "machine_id": cfg.machine_id,
                "machine_name": cfg.name,
                "production_count": o["count"],
                "good_units": o["good"],
                "defective_units": o["defective"],
                "cycle_time": (o["cycle_sum"] / o["count"]) if o["count"] else None,
                "ideal_cycle_time": cfg.cycle_time_s,
                "downtime_s": o["downtime"],
                "status": o["status"],
                "utilization": o["busy"] / self.tick_seconds,
                "busy_s": o["busy"],
                "starved_s": o["starved"],
                "blocked_s": o["blocked"],
                "queue_length": self._st[i].queue,
            })
        return records

    def run(self, ticks: int) -> list[dict[str, Any]]:
        """Run ``ticks`` steps (starting the simulation if it is ready)."""
        if ticks < 0:
            raise ValueError("ticks must be >= 0")
        if self.state == STATE_READY:
            self.start()
        out: list[dict[str, Any]] = []
        for _ in range(ticks):
            out.extend(self.step())
        return out

    def snapshot(self) -> list[dict[str, Any]]:
        """Current internal state per machine (used by the UI and by tests)."""
        return [
            {
                "machine_id": c.machine_id, "name": c.name, "status": s.last_status,
                "queue": s.queue, "in_progress": s.remaining is not None and not s.waiting,
                "waiting": s.waiting,
            }
            for c, s in zip(self.configs, self._st)
        ]

    # --------------------------------------------------------------- internals
    @staticmethod
    def _sample_cycle(cfg: MachineConfig, rng: np.random.Generator) -> float:
        if cfg.cycle_cv <= 0:
            return cfg.cycle_time_s
        sigma = math.sqrt(math.log(1.0 + cfg.cycle_cv**2))
        mu = math.log(cfg.cycle_time_s) - sigma**2 / 2.0
        return max(0.5, float(rng.lognormal(mu, sigma)))

    def _pull(self, i: int) -> bool:
        if i == 0:
            return True  # unlimited raw material
        if self._st[i].queue > 0:
            self._st[i].queue -= 1
            return True
        return False

    def _release(self, i: int) -> bool:
        if i == len(self.configs) - 1:
            return True  # finished goods leave the line
        nxt = self._st[i + 1]
        if nxt.queue < self.configs[i + 1].buffer_capacity:
            nxt.queue += 1
            return True
        return False

    def _step_station(self, i: int) -> dict[str, Any]:
        cfg, st, rng, T = self.configs[i], self._st[i], self._rngs[i], self.tick_seconds
        out = dict(count=0, good=0, defective=0, busy=0.0, downtime=0.0,
                   starved=0.0, blocked=0.0, cycle_sum=0.0, status=STATUS_IDLE)

        def down(status: str) -> dict[str, Any]:
            out.update(status=status, downtime=T)
            st.last_busy = 0.0
            return out

        if st.breakdown_left > 0:
            st.breakdown_left -= 1
            return down(STATUS_BREAKDOWN)
        if st.maint_left > 0:
            st.maint_left -= 1
            return down(STATUS_MAINTENANCE)
        if cfg.pm_interval_min > 0 and st.since_service_s >= cfg.pm_interval_min * 60:
            st.since_service_s = 0.0
            st.maint_left = max(1, math.ceil(cfg.pm_duration_min * 60 / T)) - 1
            return down(STATUS_MAINTENANCE)

        hazard = 1.0 - math.exp(-T / (cfg.mtbf_min * 60.0))
        if cfg.pm_interval_min > 0:
            hazard *= PM_HAZARD_FACTOR
        hazard *= st.last_busy  # machines only wear while working
        if rng.random() < hazard:
            mean_ticks = cfg.mttr_min * 60.0 / T
            duration = max(1, int(round(rng.gamma(4.0, mean_ticks / 4.0))))
            st.breakdown_left = duration - 1
            return down(STATUS_BREAKDOWN)

        time_left = T
        while time_left > 1e-9:
            if st.waiting:
                if self._release(i):
                    st.waiting = False
                    st.remaining = None
                    continue
                out["blocked"] += time_left
                break
            if st.remaining is None:
                if not self._pull(i):
                    out["starved"] += time_left
                    break
                st.cycle_cur = self._sample_cycle(cfg, rng)
                st.remaining = st.cycle_cur
            spend = min(time_left, st.remaining)
            out["busy"] += spend
            time_left -= spend
            st.remaining -= spend
            if st.remaining <= 1e-9:
                out["count"] += 1
                out["cycle_sum"] += st.cycle_cur
                if rng.random() < cfg.defect_rate:
                    out["defective"] += 1          # scrapped, leaves the line
                    st.remaining = None
                else:
                    out["good"] += 1
                    if self._release(i):
                        st.remaining = None
                    else:
                        st.waiting = True
        st.last_busy = out["busy"] / T
        st.since_service_s += out["busy"]
        out["status"] = STATUS_RUNNING if out["busy"] > 0 else STATUS_IDLE
        return out


def run_headless(
    configs: list[MachineConfig] | None = None,
    ticks: int = 480,
    seed: int | None = None,
    tick_seconds: float = TICK_SECONDS,
    start_time: datetime | None = None,
) -> pd.DataFrame:
    """Run a complete simulation without a UI and return all records as a DataFrame."""
    sim = FactorySimulator(configs, tick_seconds=tick_seconds, seed=seed, start_time=start_time)
    records = sim.run(ticks)
    df = pd.DataFrame(records, columns=RECORD_COLUMNS)
    if not df.empty:
        df["timestamp"] = pd.to_datetime(df["timestamp"])
    return df
