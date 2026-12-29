# PHASE 14H — FINAL STRESS-TESTING REPORT

**Project:** 4-1 LOGPLUS Route Intelligence  
**Milestone:** Phase 14H — Travel-Time, Vehicle Availability, Capacity, and Deadline Stress Testing  
**Final status:** **TECHNICAL PASS — SIMULATION ONLY**  
**Report date:** 28 December 2026  
**Baseline reference:** `phase14g-v1.0.0` (Phase 14G baseline preserved)

---

## 1. Executive summary

Phase 14H evaluated how the Phase 14G.2 multi-shift VRPTW optimizer responds to controlled changes in estimated travel duration, modeled vehicle availability, vehicle capacity, and strict delivery time windows.

The final audited results are:

- **Phase 14H.1 baseline:** 6/6 sessions feasible; 25/25 delivery stops served; 129.539 km; estimated total cost Rp1,239,924; 10 vehicle shifts; 0 minutes waiting.
- **Phase 14H.2 travel-time stress:** all three travel-duration scenarios remained feasible for all six sessions and served all 25 stops. Total estimated cost increased by Rp319 in each stressed scenario compared with baseline.
- **Phase 14H.3 vehicle-availability stress:** all four vehicle-exclusion proxy scenarios remained feasible for all six sessions and served all 25 stops. The largest cost increase occurred when VEH001 was modeled as unavailable.
- **Phase 14H.4 capacity stress:** both 90% and 80% capacity scenarios remained feasible for all six sessions and served all 25 stops.
- **Phase 14H.4 deadline stress V2:** both slack-aware valid scenarios remained feasible for all six sessions and served all 25 stops. The separate deliberately invalid STOP-602 scenario was correctly rejected by validation.
- **Cost reconciliation:** the SHD-BKS-004 cost difference between deadline -15 and -30 minutes was reconciled to the distance allocation across vehicles with different per-kilometer rates. No arithmetic inconsistency was found.

All findings are limited to the synthetic/simulation inputs and cost assumptions documented below. They do not establish real-world delivery performance, savings, live traffic accuracy, or operational readiness.

## 2. Scope, source data, and experiment conventions

The Phase 14H experiments use copies of the Phase 14G simulation input set. The Phase 14G input directory is treated as the immutable source:

`data/samples/phase14_bekasi_pilot/phase14g_inputs/`

Generated Phase 14H inputs are separated from the source under:

- `data/samples/phase14_bekasi_pilot/phase14h_inputs/`
- `data/samples/phase14_bekasi_pilot/phase14h4_deadline_stress_v2/`

The optimizer and scenario generators were run with the `SIMULATION ONLY` label. The common optimizer settings used for the reported experiments include `medium_100pct` cost scenario and waiting-cost assumption of Rp150/minute. All reported sessions in the final accepted valid experiments recorded zero waiting minutes.

**Counting convention:** six sessions contain 25 stops in total. “6/6 feasible” and “25/25 served” refer to the six-session experiment set, not to a separate real dispatch observation.

## 3. Consolidated comparison of results

### 3.1 Phase 14H.1 baseline and Phase 14H.2 travel-time stress

The travel-time scenarios multiply estimated OD travel durations by 1.10, 1.20, and 1.30. The travel-time generator changes `duration_min` in the two travel matrices; other copied scenario inputs remain unchanged.

| Experiment | Feasible sessions | Stops served | Vehicle shifts | Total distance | Distance cost | Fixed cost | Estimated total cost | Waiting |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 14H.1 baseline | 6/6 | 25/25 | 10 | 129.539 km | Rp424,924 | Rp815,000 | **Rp1,239,924** | 0 min |
| 14H.2 `plus_10pct` | 6/6 | 25/25 | 10 | 129.639 km | — | — | **Rp1,240,243** | 0 min |
| 14H.2 `plus_20pct` | 6/6 | 25/25 | 10 | 129.639 km | — | — | **Rp1,240,243** | 0 min |
| 14H.2 `plus_30pct` | 6/6 | 25/25 | 10 | 129.639 km | — | — | **Rp1,240,243** | 0 min |

The final cost increase in each travel-time scenario is **Rp319** over baseline (approximately 0.026%). The aggregate distance increases by 0.100 km. The reported cost model has no separate elapsed-time charge; the cost change is reflected in the optimizer's selected distance/route result.

**SHD-BKS-006 timing interpretation:** the stressed route could finish earlier on the clock because the optimizer selected a different route order and an earlier vehicle start. The vehicle's start-to-finish elapsed span nevertheless increased from 215 minutes at baseline to 226, 237, and 250 minutes at +10%, +20%, and +30%, respectively. An earlier clock finish must not be misinterpreted as a shorter modeled journey.

### 3.2 Phase 14H.3 vehicle-availability stress

The corrected compatibility method preserves all 48 candidate rows and all four candidate vehicle IDs per session. The selected vehicle is modeled as unavailable by setting both `capacity_kg` and `capacity_m3` to zero in its 12 vehicle-shift rows. It remains in the candidate table for schema compatibility and must not be assigned positive-demand stops.

| Experiment | Feasible sessions | Stops served | Unique usable vehicle IDs in routes | Vehicle shifts | Total distance | Estimated total cost | Cost change vs baseline |
|---|---:|---:|---|---:|---:|---:|---:|
| 14H.1 baseline | 6/6 | 25/25 | 3: VEH001, VEH002, VEH003 | 10 | 129.539 km | **Rp1,239,924** | — |
| VEH001 unavailable | 6/6 | 25/25 | 3: VEH002, VEH003, VEH004 | 9 | 129.040 km | **Rp1,465,857** | +Rp225,933 (+18.22%) |
| VEH002 unavailable | 6/6 | 25/25 | 2: VEH001, VEH003 | 10 | 129.539 km | **Rp1,285,213** | +Rp45,289 (+3.65%) |
| VEH003 unavailable | 6/6 | 25/25 | 3: VEH001, VEH002, VEH004 | 9 | 129.040 km | **Rp1,252,141** | +Rp12,217 (+0.99%) |
| VEH004 unavailable | 6/6 | 25/25 | 3: VEH001, VEH002, VEH003 | 10 | 129.539 km | **Rp1,239,924** | Rp0 (0.00%) |

All four scenarios retained full stop coverage. The VEH004-unavailable scenario had no cost impact because VEH004 was not used in the baseline solution. The VEH001-unavailable scenario produced the largest modeled cost increase.

### 3.3 Phase 14H.4 capacity stress

Both weight and volume capacities were reduced in all 48 availability rows. Other scenario inputs were retained from the copied source.

| Experiment | Feasible sessions | Stops served | Vehicle shifts | Total distance | Distance cost | Fixed cost | Estimated total cost | Waiting |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Capacity 90% | 6/6 | 25/25 | 9 | 129.040 km | Rp468,456 | Rp805,000 | **Rp1,273,456** | 0 min |
| Capacity 80% | 6/6 | 25/25 | 10 | 129.539 km | Rp460,101 | Rp925,000 | **Rp1,385,101** | 0 min |

Reducing capacity from 90% to 80% increased estimated total cost by **Rp111,645 (approximately 8.77%)**. The fixed-cost component increased by Rp120,000 because the optimizer used one additional vehicle shift; distance cost decreased by Rp8,355. SHD-BKS-004 illustrates the capacity response: at 90%, VEH004 served all three stops; at 80%, the optimizer split the stops between VEH002 and VEH004 because the reduced VEH004 volume capacity was below the aggregate simulated shipment volume.

### 3.4 Phase 14H.4 deadline stress V2 — valid scenarios

The V2 generator applies the requested reduction to each strict `time_window` stop but caps the actual reduction at that stop's available slack. All 10 `date_only` records remain unchanged. There are 15 strict `time_window` records and 10 `date_only` records in the inspected input.

| Experiment | Feasible sessions | Stops served | Vehicle shifts | Total distance | Distance cost | Fixed cost | Estimated total cost | Waiting |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `deadline_minus_15min_valid` | 6/6 | 25/25 | 11 | 132.360 km | Rp435,901 | Rp905,000 | **Rp1,340,901** | 0 min |
| `deadline_minus_30min_valid` | 6/6 | 25/25 | 11 | 131.767 km | Rp447,773 | Rp905,000 | **Rp1,352,773** | 0 min |

The -30-minute experiment had 0.593 km less total distance but Rp11,872 higher estimated cost. This is explained by the route/vehicle allocation, not by an arithmetic mismatch. SHD-BKS-004 is detailed in Section 5.

### 3.5 Phase 14H.4 deadline stress V2 — deliberately invalid STOP-602

The invalid scenario is a separate validator test, not one of the 12 valid optimizer runs.

| Check | Result |
|---|---|
| Target | SHD-BKS-006 / STOP-602 |
| Requested reduction | 15 minutes |
| Available slack before stress | 5 minutes |
| Actual reduction in invalid scenario | 15 minutes |
| Slack after stress | -10 minutes |
| Optimizer/validator exit code | 1 (expected) |
| Session summary / route generated | No |
| Validation result | Correctly rejected: latest service start is earlier than earliest service start |

The two valid scenarios cap STOP-602's actual reduction at 5 minutes, leaving 0 minutes of slack and a latest service finish of 08:55. The deliberately invalid scenario bypasses that cap for STOP-602 only, creating the expected -10-minute slack and validation rejection.

### 3.6 Summary across the final accepted experiments

| Phase / experiment family | Run set | Feasibility / coverage result | Main aggregate outcome |
|---|---:|---|---|
| 14H.1 baseline | 6 sessions | 6/6 feasible; 25/25 stops | 129.539 km; Rp1,239,924 |
| 14H.2 travel-time stress | 3 scenarios × 6 sessions | Each scenario 6/6 feasible; 25/25 stops | Rp1,240,243 per scenario |
| 14H.3 vehicle-availability stress | 4 scenarios × 6 sessions | Each scenario 6/6 feasible; 25/25 stops | Cost range Rp1,239,924–Rp1,465,857 |
| 14H.4 capacity stress | 2 scenarios × 6 sessions | Each scenario 6/6 feasible; 25/25 stops | Rp1,273,456 (90%); Rp1,385,101 (80%) |
| 14H.4 deadline V2 valid | 2 scenarios × 6 sessions | Each scenario 6/6 feasible; 25/25 stops | Rp1,340,901 (-15); Rp1,352,773 (-30) |
| 14H.4 deadline V2 invalid | 1 validator test | Expected rejection of STOP-602 | Exit code 1; no route/session summary |

## 4. Manifests, transformation audits, and validation evidence

All paths below are relative to the project root:

`C:\AI ENGINEER ROADMAP\AI ENGINEER CLASS\4-1-logplus-route-intelligence`

### 4.1 Phase 14H.1 baseline evidence

- Baseline optimizer report and session outputs: `reports/phase14h/baseline/`
- Expected key outputs include `phase14g_session_summary.csv`, `phase14g_vehicle_shift_summary.csv`, `phase14g_route_plan.csv`, run metadata, and the optimization report.

### 4.2 Phase 14H.2 travel-time stress evidence

- Scenario inputs: `data/samples/phase14_bekasi_pilot/phase14h_inputs/travel_time_stress/`
- Generator manifest and row-level transformation audits: `reports/phase14h/travel_time_stress/generator/`
- Manifest files: `PHASE14H_SCENARIO_MANIFEST.json` and `PHASE14H_SCENARIO_MANIFEST.csv`
- Row-level audits: `plus_10pct_transform_audit.csv`, `plus_20pct_transform_audit.csv`, and `plus_30pct_transform_audit.csv`
- Optimizer run evidence: `reports/phase14h/travel_time_stress/` (scenario run subfolders such as `plus_10pct`, `plus_20pct`, and `plus_30pct`).

### 4.3 Phase 14H.3 vehicle-availability stress evidence

- Scenario inputs: `data/samples/phase14_bekasi_pilot/phase14h_inputs/vehicle_availability_stress/`
- Generator manifest and embedded per-file SHA-256 integrity audit: `reports/phase14h/vehicle_availability_stress/generator/`
- Manifest files: `PHASE14H3_AVAILABILITY_SCENARIO_MANIFEST.json` and `PHASE14H3_AVAILABILITY_SCENARIO_MANIFEST.csv`
- The JSON manifest stores each scenario's `file_audit` records, including source/scenario SHA-256 values and whether each copied input is identical to the Phase 14G source. The CSV is the flattened scenario summary.
- Optimizer run evidence: `reports/phase14h/vehicle_availability_stress/`.

### 4.4 Phase 14H.4 capacity and original deadline generator evidence

- Scenario inputs: `data/samples/phase14_bekasi_pilot/phase14h_inputs/capacity_deadline_stress/`
- Generator manifest and transformation audits: `reports/phase14h/capacity_deadline_stress/generator/`
- Manifest files: `PHASE14H4_CAPACITY_DEADLINE_MANIFEST.json` and `PHASE14H4_CAPACITY_DEADLINE_MANIFEST.csv`
- Row-level audits: `capacity_90pct_transform_audit.csv`, `capacity_80pct_transform_audit.csv`, `deadline_minus_15min_transform_audit.csv`, and `deadline_minus_30min_transform_audit.csv`
- Optimizer run evidence, including the accepted full capacity runs: `reports/phase14h/capacity_deadline_stress/`

The original deadline -15/-30 datasets were found to contain a mathematically infeasible STOP-602 record, which caused dataset-wide validation rejection for each session invocation. Those original deadline results are superseded for valid deadline sensitivity analysis by the slack-aware V2 scenarios below. The original generator/audits remain useful provenance and should not be deleted or rewritten.

### 4.5 Phase 14H.4 deadline stress V2 evidence

- Scenario inputs: `data/samples/phase14_bekasi_pilot/phase14h4_deadline_stress_v2/`
- Generator manifest and transformation audits: `reports/phase14h/deadline_stress_v2/generator/`
- Manifest files: `PHASE14H4_DEADLINE_V2_MANIFEST.json` and `PHASE14H4_DEADLINE_V2_MANIFEST.csv`
- Row-level audits:
  - `deadline_minus_15min_valid_transform_audit.csv`
  - `deadline_minus_30min_valid_transform_audit.csv`
  - `deadline_invalid_STOP602_transform_audit.csv`
- All 13 optimizer/validator run folders and combined outputs: `reports/phase14h/deadline_stress_v2/optimizer_runs/`
- Key consolidated evidence: `full_experiment_summary.csv` and `session_summary_combined.csv`
- Invalid STOP-602 run folder: `validation_invalid_STOP602_SHD-BKS-006/` (contains `console.log`; no session summary is expected).

### 4.6 Unit-test and smoke-test evidence

The following test suites were reported as passing in the project terminal:

| Component | Unit-test command | Reported result |
|---|---|---:|
| 14H.2 travel-time generator | `python -m unittest discover -s tests -p "test_phase14h_scenarios.py" -v` | 4/4 PASS |
| 14H.3 vehicle-availability generator (corrected v2 package) | `python -m unittest discover -s tests -p "test_phase14h_availability_scenarios.py" -v` | 6/6 PASS |
| 14H.4 capacity/deadline generator | `python -m unittest discover -s tests -p "test_phase14h4_scenarios.py" -v` | 7/7 PASS |
| 14H.4 deadline generator V2 | `python -m unittest discover -s tests -p "test_phase14h4_deadline_scenarios.py" -v` | 7/7 PASS |

Smoke-test evidence reported in the project run folders includes:

- Travel-time stress: +10% smoke run for SHD-BKS-001; full scenario results for all six sessions in each of +10%, +20%, and +30%.
- Vehicle availability: VEH001-unavailable smoke run for SHD-BKS-001; all four vehicle-exclusion scenarios completed for six sessions each. The smoke/full route outputs were checked to ensure the zero-capacity proxy vehicle was not assigned stops.
- Capacity stress: capacity 90% and 80% smoke runs for SHD-BKS-004; final full runs for all six sessions in both scenarios.
- Original deadline stress: smoke runs correctly exposed STOP-602's mathematical infeasibility; those scenarios were superseded for valid deadline sensitivity testing by V2.
- Deadline V2: valid -15 and -30 smoke runs for SHD-BKS-006 both returned FEASIBLE with 4/4 stops served; the separate invalid STOP-602 test returned the expected validation rejection.

The PowerShell/terminal output pasted during the project audit is evidence of the reported results. Unless terminal output was explicitly redirected to a file, the test transcript itself is not automatically saved by `unittest`; preserve a copy in the project if a persistent transcript is required.

## 5. SHD-BKS-004 deadline cost reconciliation

The -15 and -30 minute valid deadline scenarios use the same two vehicle types but assign different stops and distance to them.

| Scenario | Vehicle | Stops in route plan | Distance | Rate | Recalculated distance cost | Recorded distance cost | Fixed cost |
|---|---|---|---:|---:|---:|---:|---:|
| -15 min | VEH001 — Blind Van | STOP-401 | 10.900 km | Rp3,200/km | Rp34,880 | Rp34,880 | Rp75,000 |
| -15 min | VEH003 — Light Truck Box | STOP-403, STOP-402 | 2.641 km | Rp4,800/km | Rp12,677 | Rp12,677 | Rp125,000 |
| -30 min | VEH001 — Blind Van | STOP-403 | 1.701 km | Rp3,200/km | Rp5,443 | Rp5,443 | Rp75,000 |
| -30 min | VEH003 — Light Truck Box | STOP-401, STOP-402 | 11.247 km | Rp4,800/km | Rp53,986 | Rp53,986 | Rp125,000 |

Totals:

| Metric | Deadline -15 | Deadline -30 | Difference (-30 minus -15) |
|---|---:|---:|---:|
| Total distance | 13.541 km | 12.948 km | -0.593 km |
| Distance cost | Rp47,557 | Rp59,429 | +Rp11,872 |
| Fixed cost | Rp200,000 | Rp200,000 | Rp0 |
| Estimated total cost | **Rp247,557** | **Rp259,429** | **+Rp11,872 (+4.80%)** |

The arithmetic matches the vehicle rates after rounding to the nearest rupiah. The total distance decreased, but more distance was assigned to VEH003 (Rp4,800/km) and less to VEH001 (Rp3,200/km). This explains why distance cost increased despite lower aggregate distance. No cost-calculation defect was identified in the provided shift summaries.

This reconciliation validates the reported per-vehicle distance-cost arithmetic; it is not an independent reconstruction of every depot-to-stop and stop-to-depot OD leg from the travel matrix.

## 6. Five simulation limitations and interpretation rules

1. **Simulation-only data and assumptions.** The demand/session data, route history, costs, capacity factors, and stress scenarios are synthetic or controlled assumptions. Results must not be presented as actual company performance, realized savings, actual customer outcomes, or approved operating policy.

2. **Estimated static travel matrices, not live road conditions.** The OD matrices are estimated synthetic inputs. The +10%, +20%, and +30% experiments are controlled sensitivity multipliers; they do not validate Google Maps/live traffic, congestion by time of day, weather, incidents, road restrictions, or actual travel-time prediction accuracy.

3. **Vehicle unavailability is a zero-capacity proxy.** The Phase 14H.3 method preserves four candidate IDs per session for optimizer schema compatibility and sets the selected vehicle's weight and volume capacity to zero. This is not an actual fleet status, maintenance record, driver absence, or physical vehicle withdrawal. The selected vehicle must not be counted as usable capacity in interpretation.

4. **Capacity and deadline stress are mathematical transformations.** Capacity 90%/80% scales modeled weight and volume capacity in availability rows; it does not validate loading geometry, axle limits, pallet fit, stacking, or vehicle-specific physical constraints. Deadline V2 tightens only strict `time_window` records; `date_only` records remain full-day windows because no narrower operating hours were supplied. Requested deadline reductions can be capped by actual stop slack. The invalid STOP-602 case is intentionally artificial and exists only to test validation.

5. **Modeled costs and solver feasibility are not operational or optimality guarantees.** Reported total cost is based on the modeled distance charge, fixed vehicle-shift costs, and waiting-cost parameter (Rp150/minute); all accepted final experiment summaries recorded zero waiting. These totals do not establish complete real operating cost (for example, fuel variation, tolls, maintenance, driver overtime, loading labor, or overhead). A feasible OR-Tools solution is a feasible solution under the supplied model and configured run limit; it is not proof of global optimality or a guarantee of dispatch performance.

### Persistent technical warning: validator label `BLOCKED`

The optimizer repeatedly emitted the following warning even when readiness checks passed:

```text
WARNING: teks status validator masih mengandung BLOCKED, tetapi optimizer_ready=true dan unresolved rows=0. Periksa dan sinkronkan label status validator.
```

The accompanying output reported `Dataset readiness: PASS`, `Availability unresolved: 0`, and `Fixed cost unresolved: 0`. For the accepted runs, this warning was treated as a **known validator-text/status-label mismatch**, not as a failed dataset-readiness result. It remains a technical cleanup item and must not be silently removed from this report or described as fixed. Preserve the original console logs so the warning remains traceable.

## 7. Final milestone decision

**PHASE 14H — TECHNICAL PASS — SIMULATION ONLY**

The final accepted stress-test suites completed with the reported pass criteria:

- Travel-time: 3 scenarios; all six sessions feasible in each.
- Vehicle availability: 4 zero-capacity proxy scenarios; all six sessions feasible in each; excluded vehicles were not assigned positive-demand stops.
- Capacity: 90% and 80%; all six sessions feasible in each; all 25 stops served.
- Deadline V2: -15 and -30 slack-aware valid scenarios; all six sessions feasible in each; all 25 stops served.
- Invalid deadline: STOP-602 rejected as mathematically infeasible, as designed.
- SHD-BKS-004 cost reconciliation: passed arithmetically.

No baseline or accepted experiment output is to be modified as part of closing this milestone. Phase 14G source inputs remain the immutable reference. The known `BLOCKED` validator text warning remains documented.

## 8. Selective Git commit and tag procedure

### 8.1 Save this report

Save this file in the project at:

`reports/phase14h/PHASE14H_FINAL_REPORT.md`

From the project root, create the folder if needed:

```powershell
New-Item -ItemType Directory -Force "reports/phase14h" | Out-Null
```

### 8.2 Inspect Git before staging

```powershell
git status --short
git diff --cached --name-only
git tag --list "phase14g-v1.0.0"
```

Confirm that `phase14g-v1.0.0` is present. Review any already-staged files before proceeding. If unrelated files are already staged, unstage only those specific paths with `git restore --staged <path>`; do not reset the entire index unless that is intentionally desired.

### 8.3 Stage only Phase 14H artifacts

Run from the repository root. This stages the Phase 14H evidence tree, the Phase 14H generated input trees, and the named Phase 14H generator/test/documentation files. It deliberately does **not** stage `phase14g_inputs`, the whole repository, or unrelated older untracked phase files.

```powershell
git add -- reports/phase14h/
git add -- data/samples/phase14_bekasi_pilot/phase14h_inputs/
git add -- data/samples/phase14_bekasi_pilot/phase14h4_deadline_stress_v2/

git add -- `
  src/phase14h_scenarios.py `
  src/phase14h_availability_scenarios.py `
  src/phase14h4_scenarios.py `
  src/phase14h4_deadline_scenarios.py `
  scripts/build_phase14h_travel_time_scenarios.py `
  scripts/build_phase14h_vehicle_availability_scenarios.py `
  scripts/build_phase14h4_capacity_deadline_scenarios.py `
  scripts/build_phase14h4_deadline_scenarios.py `
  scripts/run_phase14h4_deadline_v2_experiments.ps1 `
  tests/test_phase14h_scenarios.py `
  tests/test_phase14h_availability_scenarios.py `
  tests/test_phase14h4_scenarios.py `
  tests/test_phase14h4_deadline_scenarios.py `
  README_PHASE_14H_TRAVEL_TIME.md `
  README_PHASE_14H3_VEHICLE_AVAILABILITY.md `
  README_PHASE_14H4_CAPACITY_DEADLINE.md `
  README_PHASE14H4_DEADLINE_V2.md
```

If one of the listed source/documentation files is not present under that exact name, stop and inspect `git status --short` / `Get-ChildItem` rather than substituting a broad `git add .` command. Keep the corrected Phase 14H.3 availability package (the synchronized zero-capacity compatibility version) as the version staged for the milestone.

### 8.4 Review the staged change set

```powershell
git diff --cached --check
git diff --cached --stat
git diff --cached --name-only
```

Check that every staged path belongs to Phase 14H. In particular, confirm that none of these were staged:

- `data/samples/phase14_bekasi_pilot/phase14g_inputs/`
- unrelated Phase 3–14G source/report/data files;
- unrelated old untracked files from earlier development phases.

The older untracked files may remain visible as `??` in `git status --short`; that is acceptable. They should remain unstaged and must not be added just to make the working tree clean.

### 8.5 Commit Phase 14H

```powershell
git commit -m "Complete Phase 14H stress testing and final audit"
```

### 8.6 Create an annotated milestone tag

First check that the tag does not already exist:

```powershell
git tag --list "phase14h-v1.0.0"
```

If no tag is returned, create it:

```powershell
git tag -a phase14h-v1.0.0 -m "Phase 14H technical pass - simulation only"
```

If it already exists, inspect it rather than force-replacing it:

```powershell
git show phase14h-v1.0.0 --no-patch
```

### 8.7 Verify the milestone

```powershell
git show --stat --oneline HEAD
git tag --list "phase14g-v1.0.0"
git tag --list "phase14h-v1.0.0"
git status --short
```

Expected: the new Phase 14H commit is at `HEAD`, both Phase 14G and Phase 14H tags are present, and any unrelated old untracked files remain unstaged. The instructions above create a **local** commit and tag; pushing to a remote is a separate action and is not performed by these commands.

---

**End of report — PHASE 14H: TECHNICAL PASS — SIMULATION ONLY**
