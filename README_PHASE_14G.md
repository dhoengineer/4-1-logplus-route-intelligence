# Phase 14G — Multi-Shift VRPTW Dataset Preparation

**SIMULATION ONLY.** This add-on builds a separate Phase 14G dataset. It does not change Phase 5/7/10 optimizers, Phase 14E/14F reports, `data/processed`, or `data/real`.

## Why this preparation stage exists

The current `data/processed` files contain the early 4-location / 3-stop placeholder batch. They are not the 14-location Bekasi pilot and must not be used as Phase 14G inputs.

Phase 14G creates a dedicated input dataset from `pilot_bekasi_multidrop_delivery-v2.csv`:
- 14 locations and coordinates;
- six separate sessions / delivery dates and 25 delivery stops;
- source time windows and service durations;
- observed route legs including depot returns;
- a complete 14 × 13 = 182 directed OD matrix;
- vehicle master and shift-availability template.

## Provenance and estimation rules

1. Exact distances/durations are used only for directed legs recorded in the scenario.
2. Missing OD distances are estimated as Haversine distance × the median detour factor calculated from observed simulated legs.
3. Missing OD durations are estimated from distance and median speed in observed simulated legs.
4. These estimates are not OSRM road distances, live traffic, or verified road travel times.
5. Date-only deadlines use Phase 14E's simulation interpretation: 00:00:00–23:59:59 Asia/Jakarta.
6. Distance rates use previously supplied simulation assumptions: VEH001 Rp3,200/km; VEH002 Rp3,800/km; VEH003 Rp4,800/km; VEH004 Rp6,500/km.
7. Fixed/shift costs and vehicle availability are absent from the source; they remain blank and must be confirmed.

## Install

From the project root with `.venv` active:

```powershell
python -m pip install -r requirements-phase14g.txt
```

## Build the isolated dataset

Find the source CSV:

```powershell
Get-ChildItem .\data\samples\phase14_bekasi_pilot -Filter "*pilot*"
```

Then build (adjust the path if the file is stored elsewhere):

```powershell
python scripts/build_phase14g_dataset.py --source-csv "data/samples/phase14_bekasi_pilot/pilot_bekasi_multidrop_delivery-v2.csv"
```

Default output:

```text
data/samples/phase14_bekasi_pilot/phase14g_inputs/
```

The script refuses to overwrite a non-empty output directory unless `--overwrite` is supplied.

If the Phase 14C shadow CSVs are present in `data/samples/phase14_bekasi_pilot`, their vehicle assignments are added as candidate vehicle IDs. This is not proof that every candidate vehicle was available for every shift.

## Validate

```powershell
python scripts/validate_phase14g_dataset.py
```

Expected Bekasi structural profile:
- 14 locations;
- 6 sessions;
- 25 delivery stops;
- 4 vehicle IDs;
- 182 unique directed OD pairs.

A structurally complete dataset will still report `DATASET_PASS_OPTIMIZER_BLOCKED` until shift availability and fixed/shift costs are filled. This is intentional. The true OR-Tools solver is gated on these inputs.

## Files created

| File | Purpose |
|---|---|
| `locations.csv` | Location nodes and coordinates |
| `sessions.csv` | Six separate delivery dates |
| `delivery_stops.csv` | Delivery stops, excluding depot-return rows |
| `time_windows.csv` | Normalized service windows and latest arrival calculation |
| `vehicle_master.csv` | Type, capacities, distance rates, unknown fixed cost |
| `vehicle_shift_availability_template.csv` | Candidate vehicles by session; requires confirmation |
| `observed_route_legs.csv` | Observed simulated driving legs |
| `travel_matrix_estimated.csv` | Complete directed OD distance/duration matrix |
| `travel_matrix_by_vehicle_type.csv` | Directed OD duration estimates by vehicle type |
| `phase14g_metadata.json` | Counts, calibration, blockers |
| `phase14g_build_report.md` | Build provenance and limitations |
| `phase14g_validation_report.json` | Structural validation and readiness |

## Do not do these things yet

- Do not copy these files into `data/processed` or `data/real`.
- Do not rename them to trick the Phase 5/10 loader into using them.
- Do not fill availability or fixed costs by guessing.
- Do not call estimated OD values verified road distances.

After building, send `phase14g_build_report.md`, `phase14g_validation_report.json`, and `vehicle_shift_availability_template.csv`. The true multi-shift OR-Tools solver will be implemented against the verified availability schema.
