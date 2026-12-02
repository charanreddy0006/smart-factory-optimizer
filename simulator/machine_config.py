"""Machine configuration model, validation and factory defaults."""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, fields
from typing import Any

# Machine status labels shared by simulator, database and analytics.
STATUS_RUNNING = "Running"
STATUS_IDLE = "Idle"
STATUS_MAINTENANCE = "Maintenance"
STATUS_BREAKDOWN = "Breakdown"
ALL_STATUSES = (STATUS_RUNNING, STATUS_IDLE, STATUS_MAINTENANCE, STATUS_BREAKDOWN)

# (min, max) accepted for every numeric parameter (also used by the UI).
PARAM_LIMITS: dict[str, tuple[float, float]] = {
    "cycle_time_s": (1.0, 600.0),
    "cycle_cv": (0.0, 1.0),
    "defect_rate": (0.0, 0.5),
    "mtbf_min": (1.0, 100000.0),
    "mttr_min": (0.5, 600.0),
    "pm_interval_min": (0.0, 100000.0),
    "pm_duration_min": (0.5, 240.0),
    "buffer_capacity": (1, 1000),
}


@dataclass(frozen=True)
class MachineConfig:
    """Immutable, validated configuration of one production station.

    Attributes:
        machine_id: 1-based position in the line (1 = first station).
        name: Station name.
        cycle_time_s: Ideal (nominal) processing time per unit in seconds.
        cycle_cv: Coefficient of variation of the processing time (0 = constant).
        defect_rate: Probability that a processed unit is defective (0-0.5).
        mtbf_min: Mean time between failures, in minutes of busy time.
        mttr_min: Mean time to repair, in minutes.
        pm_interval_min: Preventive maintenance every N operating minutes (0 = off).
        pm_duration_min: Duration of one preventive maintenance stop, in minutes.
        buffer_capacity: Size of the input buffer in front of the station.
    """

    machine_id: int
    name: str
    cycle_time_s: float
    cycle_cv: float = 0.10
    defect_rate: float = 0.02
    mtbf_min: float = 180.0
    mttr_min: float = 10.0
    pm_interval_min: float = 0.0
    pm_duration_min: float = 10.0
    buffer_capacity: int = 20

    def __post_init__(self) -> None:
        self.validate()

    @property
    def capacity_per_hour(self) -> float:
        """Ideal production capacity in units per hour (3600 / cycle time)."""
        return 3600.0 / self.cycle_time_s

    def validate(self) -> None:
        """Raise ``ValueError`` if any parameter is out of range."""
        if not isinstance(self.machine_id, int) or self.machine_id < 1:
            raise ValueError("machine_id must be an integer >= 1")
        if not str(self.name).strip():
            raise ValueError("machine name must not be empty")
        for key, (lo, hi) in PARAM_LIMITS.items():
            value = getattr(self, key)
            if value is None or value != value:  # None / NaN
                raise ValueError(f"{key} must be a number")
            if not lo <= value <= hi:
                raise ValueError(f"{key}={value} is outside the allowed range [{lo}, {hi}]")
        if 0 < self.pm_interval_min < 10:
            raise ValueError("pm_interval_min must be 0 (disabled) or at least 10 minutes")
        if int(self.buffer_capacity) != self.buffer_capacity:
            raise ValueError("buffer_capacity must be a whole number")

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "MachineConfig":
        known = {f.name for f in fields(cls)}
        clean = {k: v for k, v in data.items() if k in known}
        clean["machine_id"] = int(clean["machine_id"])
        clean["buffer_capacity"] = int(clean.get("buffer_capacity", 20))
        return cls(**clean)


_DEFAULTS = [
    dict(name="Cutting", cycle_time_s=30, defect_rate=0.010, mtbf_min=240, mttr_min=8),
    dict(name="Drilling", cycle_time_s=40, defect_rate=0.015, mtbf_min=180, mttr_min=10),
    dict(name="Welding", cycle_time_s=55, defect_rate=0.030, mtbf_min=90, mttr_min=18),
    dict(name="Assembly", cycle_time_s=45, defect_rate=0.020, mtbf_min=200, mttr_min=12),
    dict(name="Packaging", cycle_time_s=25, defect_rate=0.005, mtbf_min=300, mttr_min=6),
]


def default_configs() -> list[MachineConfig]:
    """Return a fresh list with the five default stations."""
    return [MachineConfig(machine_id=i + 1, **d) for i, d in enumerate(_DEFAULTS)]


def configs_to_json(configs: list[MachineConfig]) -> str:
    return json.dumps([c.to_dict() for c in configs])


def configs_from_json(text: str) -> list[MachineConfig]:
    return [MachineConfig.from_dict(d) for d in json.loads(text)]
