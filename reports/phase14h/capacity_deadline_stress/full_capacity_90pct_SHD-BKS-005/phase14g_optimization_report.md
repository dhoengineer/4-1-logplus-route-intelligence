# Phase 14G.2 — Multi-Shift VRPTW

**Status: PASS**

**SIMULATION ONLY — not company operational data.**

- Cost scenario: `medium_100pct`
- Sessions solved: 1
- Feasible sessions: 1
- Stops: 5
- Stops served: 5

## Session summary

| session_id   | status   | feasible   |   stops_total |   stops_served |   vehicles_used |   vehicle_shifts_used | vehicle_ids_used   |   total_distance_km |   distance_cost_idr |   fixed_cost_idr |   estimated_total_cost_idr |   total_wait_min |   waiting_cost_per_min |   waiting_cost_idr |   objective_cost_idr_equivalent | latest_vehicle_finish_time   | report_label    |
|:-------------|:---------|:-----------|--------------:|---------------:|----------------:|----------------------:|:-------------------|--------------------:|--------------------:|-----------------:|---------------------------:|-----------------:|-----------------------:|-------------------:|--------------------------------:|:-----------------------------|:----------------|
| SHD-BKS-005  | FEASIBLE | True       |             5 |              5 |               2 |                     2 | VEH001;VEH002      |              29.961 |              102190 |           165000 |                     267190 |                0 |                    150 |                  0 |                          267190 | 2026-12-19T21:37:00+07:00    | SIMULATION ONLY |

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
