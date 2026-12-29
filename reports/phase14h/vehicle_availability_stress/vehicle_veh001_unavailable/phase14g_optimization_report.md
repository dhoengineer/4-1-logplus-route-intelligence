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
| SHD-BKS-001  | FEASIBLE | True       |             5 |              5 |               1 |                     2 | VEH002             |              19.698 |               74853 |           180000 |                     254853 |                0 |                    150 |                  0 |                          254853 | 2026-12-15T21:26:00+07:00    | SIMULATION ONLY |
| SHD-BKS-002  | FEASIBLE | True       |             4 |              4 |               1 |                     1 | VEH002             |               6.717 |               25525 |            90000 |                     115525 |                0 |                    150 |                  0 |                          115525 | 2026-12-16T09:34:00+07:00    | SIMULATION ONLY |
| SHD-BKS-003  | FEASIBLE | True       |             4 |              4 |               2 |                     2 | VEH002;VEH003      |              36.622 |              149453 |           215000 |                     364453 |                0 |                    150 |                  0 |                          364453 | 2026-12-17T15:53:00+07:00    | SIMULATION ONLY |
| SHD-BKS-004  | FEASIBLE | True       |             3 |              3 |               1 |                     1 | VEH004             |              13.042 |               84774 |           175000 |                     259774 |                0 |                    150 |                  0 |                          259774 | 2026-12-18T22:45:00+07:00    | SIMULATION ONLY |
| SHD-BKS-005  | FEASIBLE | True       |             5 |              5 |               1 |                     2 | VEH002             |              29.961 |              113852 |           180000 |                     293852 |                0 |                    150 |                  0 |                          293852 | 2026-12-19T21:37:00+07:00    | SIMULATION ONLY |
| SHD-BKS-006  | FEASIBLE | True       |             4 |              4 |               1 |                     1 | VEH002             |              23     |               87400 |            90000 |                     177400 |                0 |                    150 |                  0 |                          177400 | 2026-12-21T11:17:00+07:00    | SIMULATION ONLY |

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
