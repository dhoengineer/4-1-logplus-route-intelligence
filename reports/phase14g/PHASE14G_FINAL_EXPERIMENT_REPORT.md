# Phase 14G — Final Experiment Report

**SIMULATION ONLY — Not company operational data.**

## 1. Executive Summary

- Six Bekasi delivery sessions were evaluated.
- Each cost scenario covered 25 delivery stops.
- Three fixed-cost scenarios produced 18 session-level experiments.
- All six sessions were feasible in each scenario.
- All 25 stops were served in each scenario.
- OR-Tools was used for Multi-Shift Vehicle Routing Problem with Time Windows (VRPTW).

## 2. Experimental Configuration

| Parameter | Configuration |
|---|---|
| Candidate vehicles | VEH001–VEH004 per session |
| Shift model | Shift Pagi and Shift Malam |
| Vehicle-shift availability | Simulation assumptions |
| Waiting cost | Rp150 per minute (objective equivalent) |
| Route ending | Return to LOC001 |
| Solver time limit | 20 seconds per session |
| Travel time source | Estimated synthetic OD matrix |
| Data classification | SIMULATION ONLY |

## 3. Scenario Comparison

| Metric | Low 75% | Medium 100% | High 150% |
|---|---:|---:|---:|
| Feasible sessions | 6/6 | 6/6 | 6/6 |
| Stops served | 25/25 | 25/25 | 25/25 |
| Vehicle-shift used | 10 | 10 | 9 |
| Distance (km) | 129.539 | 129.539 | 129.040 |
| Distance cost | Rp424,924 | Rp424,924 | Rp462,141 |
| Fixed cost | Rp611,250 | Rp815,000 | Rp1,185,000 |
| Total transport cost | Rp1,036,174 | Rp1,239,924 | Rp1,647,141 |
| Waiting time (min) | 0 | 0 | 0 |

## 4. Main Finding — SHD-BKS-004

Under the low and medium scenarios, SHD-BKS-004 used VEH001 and VEH003 in two vehicle-shifts.

Under the high scenario, the optimizer selected VEH004 alone for all three stops.

| Metric | Medium | High |
|---|---:|---:|
| Vehicle-shifts | 2 | 1 |
| Distance | 13.541 km | 13.042 km |
| Distance cost | Rp47,557 | Rp84,774 |
| Fixed cost | Rp200,000 | Rp262,500 |
| Total cost | Rp247,557 | Rp347,274 |

The high-cost scenario reduced the number of vehicle-shifts and route distance, but increased total estimated cost. This illustrates the interaction between fixed dispatch cost, vehicle kilometre rates, and vehicle selection.

## 5. Cost Interpretation

Estimated total transport cost consists of distance cost and fixed cost for each vehicle-shift used. Waiting cost is reported separately and included in the objective equivalent. In these experiments, total waiting time was zero, so objective cost equalled estimated transport cost.

All fixed costs are assumptions. They are not verified company costs or actual supplier quotations.

## 6. Methodology and Limitations

1. The dataset contains 14 locations, six sessions, 25 delivery stops, and four candidate vehicle types.
2. Each session considered all four vehicles across two shifts.
3. The estimated OD matrix contains 182 directed pairs. Missing road legs were estimated synthetically; the matrix is not verified road-routing data.
4. Date-only deadlines use the full Asia/Jakarta calendar day assumption established in Phase 14E.
5. Shift availability and fixed costs are simulation assumptions.
6. The solver time limit was 20 seconds per session. Feasible solutions do not establish global optimality.
7. Static travel times do not capture live traffic variation.
8. The results do not validate real operational savings, actual fleet availability, or production readiness.

## 7. Final Technical Assessment

- Dataset preparation: PASS
- Vehicle-shift configuration: PASS
- Multi-Shift VRPTW execution: PASS
- Cost sensitivity execution: PASS
- Final output reconciliation: PASS

**Phase 14G result: TECHNICAL PASS — SIMULATION ONLY.**

The optimizer remains an experimental decision-support prototype. It must not be used for automatic dispatch or customer ETA commitments without verified data, operational validation, and dispatcher approval.
