# Phase 14H.3 — Vehicle Availability Stress Testing (Corrected Compatibility Package)

**SIMULATION ONLY.** This package preserves the four-candidate-per-session schema required by the existing Phase 14G.2 runner.

## Why the first attempt failed

The first generator removed 12 rows for one vehicle. The Phase 14G.2 runner checks that each session contains exactly four candidate vehicle IDs and stopped before calling OR-Tools. That was an input compatibility failure, not an optimizer infeasibility result.

## Corrected modeling approach

Keep all 48 rows and all four vehicle IDs per session. For the selected vehicle, in all six sessions and both shifts, set:

- `capacity_kg = 0`
- `capacity_m3 = 0`
- `candidate_observed_in = PHASE14H3_UNAVAILABLE_ZERO_CAPACITY_SIMULATION`

The other 36 rows remain unchanged. All non-availability input files are copied byte-for-byte. The generator verifies that every delivery stop has positive weight or volume demand, so a zero-capacity vehicle cannot satisfy any stop's capacity constraints.

This is a **zero-capacity proxy** for unavailability, not a physical fleet status record. The unavailable vehicle remains in the candidate table for schema compatibility but must not serve stops or be counted as a used vehicle. The smoke test must confirm that the optimizer accepts zero capacities and does not assign the unavailable vehicle.

## Important: Replace all three files

Extract/merge this package into the project root and replace all existing copies of:

- `src/phase14h_availability_scenarios.py`
- `scripts/build_phase14h_vehicle_availability_scenarios.py`
- `tests/test_phase14h_availability_scenarios.py`

The previous fix package had mixed revisions. This package contains a synchronized module, runner, and test suite. To verify replacement, run:

```powershell
Select-String -Path scripts/build_phase14h_vehicle_availability_scenarios.py -Pattern "Candidate vehicle IDs per session: 4", "zero-capacity rows"
Select-String -Path tests/test_phase14h_availability_scenarios.py -Pattern "disables_exactly_one_vehicle_with_zero_capacity"
```

Both commands should return matches.

## Unit tests

```powershell
python -m unittest discover -s tests -p "test_phase14h_availability_scenarios.py" -v
```

Expected: 6 tests pass.

## Rebuild the four scenarios

```powershell
python scripts/build_phase14h_vehicle_availability_scenarios.py --overwrite
```

Expected for each scenario:

- 48 availability rows retained;
- four candidate vehicle IDs per session;
- 12 rows of the selected vehicle set to zero kg and zero m3 capacity;
- 36 other vehicle rows unchanged;
- non-availability input files byte-identical to Phase 14G.

The generator overwrites only the four Phase 14H.3 input scenario folders and its own manifest files. It does not overwrite optimizer report folders.

## Smoke test VEH001 unavailable

Use a new output folder to preserve the earlier failed smoke-test record:

```powershell
python scripts/run_phase14g_optimizer.py `
  --input-dir "data/samples/phase14_bekasi_pilot/phase14h_inputs/vehicle_availability_stress/vehicle_veh001_unavailable" `
  --output-dir "reports/phase14h/vehicle_availability_stress/smoke_veh001_zero_capacity_v2_SHD-BKS-001" `
  --session-id SHD-BKS-001 `
  --time-limit 20 `
  --cost-scenario medium_100pct `
  --waiting-cost-per-min 150
```

If the optimizer rejects zero capacities, stop. Do not launch full experiments; inspect its capacity validation and constraint implementation. If it runs, inspect the route plan and vehicle-shift summary: VEH001 must serve zero stops and must not be counted as a used vehicle. A `FEASIBLE` result is not required to pass the smoke test; a correctly reported `INFEASIBLE` result can also be valid if caused by the scenario constraints.
