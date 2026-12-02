# Methodology

## 1. Simulation model and assumptions
- **Time**: discrete ticks, 1 tick = 60 s of factory time (configurable).
- **Flow**: station 1 has unlimited raw material. Station *i* releases each good unit into the input buffer of
  station *i+1*. Stations are evaluated downstream-first each tick, so a unit moves at most one station per tick.
- **Buffers**: finite (default 20 units). A station with an empty input buffer is **starved**; one whose finished
  unit cannot enter a full downstream buffer is **blocked**. Both are idle time.
- **Cycle time**: log-normal around the nominal cycle time with coefficient of variation `cycle_cv` (default 10%).
- **Defects**: each completed unit is defective with probability `defect_rate`; defective units are scrapped.
- **Breakdowns**: at the start of each tick a working machine fails with probability
  `1 - exp(-tick / MTBF) × (previous tick busy fraction)`. Repair time ~ Gamma(shape 4, mean MTTR), rounded to whole
  ticks (≥1). During a breakdown the machine produces nothing; the unit in process is kept and resumed.
- **Preventive maintenance (PM)**: if `pm_interval_min > 0`, the machine stops for `pm_duration_min` after that many
  busy minutes. Assumption: PM halves the breakdown hazard (`PM_HAZARD_FACTOR = 0.5`).
- **Status per tick**: Breakdown, Maintenance, Running (busy > 0) or Idle (operational but starved/blocked).
- A breakdown/maintenance tick counts as a full tick of downtime (resolution assumption).
- Defaults (cycle s / MTBF min / MTTR min): Cutting 30/240/8, Drilling 40/180/10, Welding 55/90/18,
  Assembly 45/200/12, Packaging 25/300/6. Seed makes runs reproducible.

## 2. Production metrics
Planned time = ticks × tick length. For each station:
- Defect % = defective / units processed; Throughput = units processed / planned hours.
- Utilisation = busy time / planned time; *active utilisation* = busy / (planned − downtime).
- Downtime = breakdown + maintenance seconds; average cycle time is weighted by units.
- Station efficiency = good units / (planned time / ideal cycle time).

Line level (sequential flow): *units entered* = units completed at station 1; *finished goods* = good units of the
last station; *scrapped* = defective units of all stations; *total production* = finished + scrapped; WIP = entered −
total. Line throughput = finished goods per hour.

## 3. OEE
- **Availability** = (planned − downtime) / planned.
- **Performance** = (Σ ideal cycle time × units) / (planned − downtime), capped at 1. Idle time and slow cycles reduce it.
- **Quality** = good units / units processed.
- **OEE** = A × P × Q. Any zero denominator gives 0 (zero downtime gives A = 1).
- **Line OEE** = mean station availability × (line exit rate / slowest ideal capacity) × (finished / (finished + scrapped)).

## 4. Bottleneck detection
Plain "lowest output" fails in a serial line: everything after the constraint is starved and produces less, so the
*last* station often has the lowest count. The detector scores every station (0–1):

`score = (0.35·constraint + 0.20·load + 0.20·queue + 0.15·starvation + 0.10·downtime) × (1 − blocked share)`

| Signal | Definition |
|--------|-----------|
| constraint | min effective capacity ÷ station effective capacity; effective capacity = 3600 / avg cycle × availability |
| load | busy time ÷ operational time |
| queue | average input buffer length ÷ largest average queue |
| starvation | share of planned time the **next** station is starved |
| downtime | downtime share ÷ largest downtime share |

A station that is frequently blocked is held back by downstream and is penalised. The highest score is the bottleneck.
Outputs: station, confidence (score gap to 2nd place), driver (cycle time / downtime / both / variability), reasons,
**estimated production loss** (bottleneck downtime ÷ cycle time = units lost to downtime), **headroom** (capacity
gain until the next constraint), comparison table and corrective action. The result also states whether the
lowest-effective-capacity station agrees with the scored one. Fewer than 10 ticks or no production → "insufficient data".

## 5. Optimisation
Rules (thresholds in `config.py`): improve bottleneck cycle time (−10%) or repair time (−30%); reduce downtime above
10% of planned time; schedule PM for stations with ≥2 breakdowns and no PM; reduce idle time above 25% (bigger buffer
when blocked, otherwise relieve upstream); flag utilisation < 50%; balance capacity when max/min ideal capacity > 1.25.
Each rule may carry parameter changes that can be loaded into the simulator controls.

**What-if**: baseline and modified configurations are simulated with identical seeds for N replications (default 5 ×
480 min) and averaged: throughput, total production, downtime, utilisation, OEE, defect rate, bottleneck (most frequent).
**These are simulated estimates, not measured savings.**
