# Phase 14H.2 — Travel-Time Stress Scenario Generator

**Status:** generator package, intended for integration into the existing project.  
**Data label:** `SIMULATION ONLY`.

## Scope

Creates three copies of the complete Phase 14G input directory:

- `plus_10pct` — duration multiplier `1.10`
- `plus_20pct` — duration multiplier `1.20`
- `plus_30pct` — duration multiplier `1.30`

Only `duration_min` is changed in:

- `travel_matrix_estimated.csv`
- `travel_matrix_by_vehicle_type.csv`

Every other input file is copied byte-for-byte. Distance, delivery stops, time windows, service times, capacities, vehicle costs, availability, shifts, and cost-sensitivity inputs are not modified. The Phase 14G source directory is hash-checked before and after generation.

Durations are rounded up to the next whole minute using `ROUND_CEILING`. This is intentionally conservative and deterministic.

## Install

Merge the `src`, `scripts`, and `tests` folders into the existing project root. Do not replace existing files with the same names; these are new Phase 14H files.

No new third-party dependency is required. The generator uses the Python standard library.

## Run

From the existing project root, with its virtual environment activated:

```powershell
python scripts/build_phase14h_travel_time_scenarios.py
```

Defaults:

- Input: `data/samples/phase14_bekasi_pilot/phase14g_inputs`
- Output: `data/samples/phase14_bekasi_pilot/phase14h_inputs/travel_time_stress`
- Reports: `reports/phase14h/travel_time_stress/generator`

To use alternate paths:

```powershell
python scripts/build_phase14h_travel_time_scenarios.py `
  --input-dir "data/samples/phase14_bekasi_pilot/phase14g_inputs" `
  --output-dir "data/samples/phase14_bekasi_pilot/phase14h_inputs/travel_time_stress" `
  --report-dir "reports/phase14h/travel_time_stress/generator"
```

By default, existing `plus_10pct`, `plus_20pct`, or `plus_30pct` folders are not overwritten. Use `--overwrite` only when intentionally regenerating these scenario folders.

## Tests

```powershell
python -m unittest discover -s tests -p "test_phase14h_scenarios.py" -v
```

## Run the optimizer

After the generator reports `GENERATOR_PASS`, execute each scenario separately:

```powershell
python scripts/run_phase14g_optimizer.py `
  --input-dir "data/samples/phase14_bekasi_pilot/phase14h_inputs/travel_time_stress/plus_10pct" `
  --output-dir "reports/phase14h/travel_time_stress/plus_10pct" `
  --time-limit 20 --cost-scenario medium_100pct --waiting-cost-per-min 150

python scripts/run_phase14g_optimizer.py `
  --input-dir "data/samples/phase14_bekasi_pilot/phase14h_inputs/travel_time_stress/plus_20pct" `
  --output-dir "reports/phase14h/travel_time_stress/plus_20pct" `
  --time-limit 20 --cost-scenario medium_100pct --waiting-cost-per-min 150

python scripts/run_phase14g_optimizer.py `
  --input-dir "data/samples/phase14_bekasi_pilot/phase14h_inputs/travel_time_stress/plus_30pct" `
  --output-dir "reports/phase14h/travel_time_stress/plus_30pct" `
  --time-limit 20 --cost-scenario medium_100pct --waiting-cost-per-min 150
```

Use the same optimizer and cost assumptions as the 14H.1 baseline. These are independent scenarios, not observations of actual traffic.

## Outputs

The generator writes a JSON and CSV manifest plus one row-level transform audit CSV per scenario. The audit records each matrix arc's original and transformed duration, multiplier, and rounding rule.

**Interpretation limit:** this test measures solver sensitivity to controlled multipliers applied to estimated synthetic OD durations. It does not establish live-traffic accuracy, company savings, or operational readiness.
