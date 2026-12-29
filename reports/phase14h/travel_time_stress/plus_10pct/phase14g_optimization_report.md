# Phase 14G.2 — Multi-Shift VRPTW

**Status: PASS**

**SIMULATION ONLY — not company operational data.**

- Cost scenario: `medium_100pct`
- Sessions solved: 6
- Feasible sessions: 6
- Stops: 25
- Stops served: 25

## Session summary

| session_id   | status   | feasible   |   stops_total |   stops_served |   vehicles_used |   vehicle_shifts_used | vehicle_ids_used   |   total_distance_km |   distance_cost_idr |   fixed_cost_idr |   estimated_total_cost_idr |   total_wait_min |   waiting_cost_per_min |   waiting_cost_idr |   objective_cost_idr_equivalent | latest_vehicle_finish_time   | report_label    |
|:-------------|:---------|:-----------|--------------:|---------------:|----------------:|----------------------:|:-------------------|--------------------:|--------------------:|-----------------:|---------------------------:|-----------------:|-----------------------:|-------------------:|--------------------------------:|:-----------------------------|:----------------|
| SHD-BKS-001  | FEASIBLE | True       |             5 |              5 |               1 |                     2 | VEH001             |              19.698 |               63033 |           150000 |                     213033 |                0 |                    150 |                  0 |                          213033 | 2026-12-15T21:35:00+07:00    | SIMULATION ONLY |
| SHD-BKS-002  | FEASIBLE | True       |             4 |              4 |               1 |                     1 | VEH001             |               6.717 |               21494 |            75000 |                      96494 |                0 |                    150 |                  0 |                           96494 | 2026-12-16T09:36:00+07:00    | SIMULATION ONLY |
| SHD-BKS-003  | FEASIBLE | True       |             4 |              4 |               2 |                     2 | VEH001;VEH002      |              36.622 |              123365 |           165000 |                     288365 |                0 |                    150 |                  0 |                          288365 | 2026-12-17T15:59:00+07:00    | SIMULATION ONLY |
| SHD-BKS-004  | FEASIBLE | True       |             3 |              3 |               2 |                     2 | VEH001;VEH003      |              13.541 |               47557 |           200000 |                     247557 |                0 |                    150 |                  0 |                          247557 | 2026-12-18T22:45:00+07:00    | SIMULATION ONLY |
| SHD-BKS-005  | FEASIBLE | True       |             5 |              5 |               1 |                     2 | VEH001             |              29.961 |               95875 |           150000 |                     245875 |                0 |                    150 |                  0 |                          245875 | 2026-12-19T21:41:00+07:00    | SIMULATION ONLY |
| SHD-BKS-006  | FEASIBLE | True       |             4 |              4 |               1 |                     1 | VEH001             |              23.1   |               73919 |            75000 |                     148919 |                0 |                    150 |                  0 |                          148919 | 2026-12-21T09:30:00+07:00    | SIMULATION ONLY |

## Modeling rules

- Every delivery stop is mandatory.
- Each vehicle-shift row is modeled as a separate OR-Tools resource.
- The same physical vehicle may be used in both shifts only because its configured intervals do not overlap.
- Weight and volume capacities are hard constraints.
- Service must finish before the end of each receiving time window.
- Each route returns to its configured base location.
- Fixed shift cost is charged only when that vehicle-shift is used.
- Waiting time is reported but is not currently part of the objective.

## Limitations

- All records and costs are simulation assumptions.
- Estimated OD distances and durations are not verified road routing data.
- The model is a static VRPTW and does not model live traffic changes.
- A feasible solution is not evidence of real-world performance.
- Results are advisory and do not enable automatic dispatch.
