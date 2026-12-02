"""Shared test helpers."""
from datetime import datetime

from simulator.machine_config import MachineConfig

START = datetime(2026, 1, 5, 6, 0, 0)


def det_configs(cycles=(20, 30, 60, 25, 15), **overrides):
    """Deterministic line: no variability, no defects, practically no breakdowns."""
    names = ["Cutting", "Drilling", "Welding", "Assembly", "Packaging"]
    base = dict(cycle_cv=0.0, defect_rate=0.0, mtbf_min=100000.0, mttr_min=5.0, buffer_capacity=10)
    base.update(overrides)
    return [MachineConfig(machine_id=i + 1, name=n, cycle_time_s=float(c), **base)
            for i, (n, c) in enumerate(zip(names, cycles))]
