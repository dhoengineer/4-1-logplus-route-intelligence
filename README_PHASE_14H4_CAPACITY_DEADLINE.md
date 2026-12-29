# Phase 14H.4 — Capacity & Deadline Stress Scenario Generator

**All scenarios are SIMULATION ONLY.** This add-on copies the complete Phase 14G input folder and applies one controlled transformation per scenario. It never edits `phase14g_inputs`.

## Four isolated scenarios

| Scenario folder | Transformation | Target file | Rows |
|---|---|---|---:|
| `capacity_90pct` | Multiply `capacity_kg` and `capacity_m3` by 0.90 | `vehicle_shift_availability_template.csv` | 48 |
| `capacity_80pct` | Multiply `capacity_kg` and `capacity_m3` by 0.80 | `vehicle_shift_availability_template.csv` | 48 |
| `deadline_minus_15min` | Advance latest service finish and latest-arrival limit by 15 minutes | `time_windows.csv` | 15 `time_window` rows |
| `deadline_minus_30min` | Advance latest service finish and latest-arrival limit by 30 minutes | `time_windows.csv` | 15 `time_window` rows |

The capacity and deadline experiments are **not combined**. This isolates the effect of each stress dimension.

## Deadline interpretation

Only records with `deadline_type=time_window` are tightened. The `earliest_service_start_datetime` and `service_duration_min` remain unchanged. `latest_service_finish_datetime` and `latest_arrival_before_service_datetime` are both moved earlier by the scenario amount; this preserves the source relationship:

`latest_arrival_before_service_datetime + service_duration_min = latest_service_finish_datetime`

All `date_only` rows remain unchanged. The inspected Phase 14G data contain 15 `time_window` rows and 10 `date_only` rows.

**Expected deliberate infeasibility:** STOP-602 has an original 08:30–09:00 service window with 25 minutes of service. Moving the latest finish 15 minutes earlier leaves only 15 minutes; moving it 30 minutes earlier leaves no service time. The generator retains and flags STOP-602 as mathematically infeasible in both deadline scenarios. This is intentional, not a generator error. Do not reinterpret date-only records as having unprovided mall operating hours.

## Capacity interpretation

Both weight and volume capacity are scaled in all 48 vehicle-shift rows. For example, a Blind Van capacity of 800 kg / 4.5 m³ becomes 720 kg / 4.05 m³ at 90%, and 640 kg / 3.6 m³ at 80%.

`vehicle_master.csv` is copied byte-identically. The confirmed per-shift candidate capacity fields in `vehicle_shift_availability_template.csv` are the fields altered for this optimizer stress experiment. Costs, shifts, availability timestamps, demand stops, travel matrices, and time windows remain unchanged in capacity scenarios.

## Install / merge

Extract the ZIP into the existing project root and merge `src`, `scripts`, and `tests`. It does not replace Phase 14G files or optimizer code.

## Unit tests

```powershell
python -m unittest discover -s tests -p "test_phase14h4_scenarios.py" -v
```

## Build scenarios

From project root:

```powershell
python scripts/build_phase14h4_capacity_deadline_scenarios.py
```

Defaults:
- Source: `data/samples/phase14_bekasi_pilot/phase14g_inputs`
- Scenario inputs: `data/samples/phase14_bekasi_pilot/phase14h_inputs/capacity_deadline_stress`
- Generator reports: `reports/phase14h/capacity_deadline_stress/generator`

Existing scenario folders are not overwritten. To deliberately rebuild all four, use:

```powershell
python scripts/build_phase14h4_capacity_deadline_scenarios.py --overwrite
```

## Optimizer runs

Use the existing Phase 14G.2 optimizer unchanged. Run a smoke test per scenario before full six-session runs:

```powershell
python scripts/run_phase14g_optimizer.py `
  --input-dir "data/samples/phase14_bekasi_pilot/phase14h_inputs/capacity_deadline_stress/capacity_90pct" `
  --output-dir "reports/phase14h/capacity_deadline_stress/smoke_capacity_90pct_SHD-BKS-001" `
  --session-id SHD-BKS-001 --time-limit 20 `
  --cost-scenario medium_100pct --waiting-cost-per-min 150
```

Repeat for the remaining three folders, changing the scenario and output directory. For `deadline_minus_15min` and `deadline_minus_30min`, specifically inspect session `SHD-BKS-006` because STOP-602 is deliberately mathematically infeasible. An infeasible solver result for that session may be the correct outcome; inspect the solver report and stop-level output rather than treating it as a generator failure.

## Audits and provenance

The builder writes:
- `PHASE14H4_CAPACITY_DEADLINE_MANIFEST.json`
- `PHASE14H4_CAPACITY_DEADLINE_MANIFEST.csv`
- One `*_transform_audit.csv` per scenario

The manifest records the SHA-256 hashes of all source files before and after generation. Each scenario is a full copy of the source input; exactly one target CSV is transformed. All non-target files, including `vehicle_master.csv`, remain byte-identical. The generator rejects duplicate stop/window/vehicle-shift keys, incomplete stop-window mapping, inconsistent service durations, malformed times, invalid capacities, incomplete six-session/four-vehicle/two-shift coverage, and unsafe output paths.

## Limitations

- Capacity factors and earlier deadlines are controlled assumptions, not actual company fleet data or customer commitments.
- The optimizer's solver outcomes must be audited; this generator only prepares input scenarios.
- OR-Tools feasibility does not prove global optimality.
- Do not use generated scenarios for dispatch or customer ETA commitments.
